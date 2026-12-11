"use client";

import Link from "next/link";
import { ArrowLeft, ArrowRight, ArrowUpRight, Bell, BookOpen } from "lucide-react";
import { useEffect, useState, useSyncExternalStore } from "react";
import ErrorState from "@/components/ui/ErrorState";
import LoadingState from "@/components/ui/LoadingState";
import StatusIcon from "@/components/info/StatusIcon";
import type { LibraryArrival, LibraryPaper, LibraryShelf, LibrarySource } from "@/lib/readingLibrary";
import { markLibrarySeen } from "@/lib/readingLibrarySeen";
import { useFetchReadingLibraryQuery } from "@/state/api";
import s from "./library.module.css";

const base = "/research/library";
const paperLink = (id: string) => `${base}?paper=${encodeURIComponent(id)}`;
const tabs = [
  { key: "notes", label: "원문과 읽기 노트", href: base },
  { key: "new", label: "기관 연구", href: base + "?section=new" },
  { key: "reference", label: "참고 논문", href: base + "?section=reference" },
  { key: "sources", label: "발행처", href: base + "?section=sources" },
] as const;
type Tab = (typeof tabs)[number]["key"];

const shelves: Record<LibraryShelf, { section: Tab; title: string; empty: string; scope: string }> = {
  institution: {
    section: "new", title: "기관이 새로 낸 연구",
    // ui-text: names
    empty: "J.P. Morgan·AQR·Two Sigma 같은 기관의 연구 목록에 새 글이 올라오면 여기에 쌓이고 알림이 갑니다.",
    scope: "최상위 금융기관·퀀트 운용사·연구소가 직접 발행한 연구",
  },
  reference: {
    section: "reference", title: "참고 논문",
    empty: "최상위 학술지와 공식 워킹페이퍼 가운데 자산가격·퀀트·시장 국면 연구가 여기에 쌓입니다.",
    scope: "최상위 학술지와 중앙은행·NBER 워킹페이퍼 중 투자 연구만. 알림 없이 쌓입니다.",
  },
};

const kst = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul", year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
});

function External({ href, children }: { href: string; children: React.ReactNode }) {
  return <a href={href} target="_blank" rel="noopener noreferrer">{children}<ArrowUpRight size={15} aria-hidden /></a>;
}

function subscribeMemo(callback: () => void) {
  window.addEventListener("storage", callback);
  window.addEventListener("insight-library-memo", callback);
  return () => {
    window.removeEventListener("storage", callback);
    window.removeEventListener("insight-library-memo", callback);
  };
}

function ReadingMemo({ id }: { id: string }) {
  const key = "insight-library-memo:" + id;
  const read = () => {
    try { return window.localStorage.getItem(key) ?? ""; }
    catch { return ""; }
  };
  const saved = useSyncExternalStore(subscribeMemo, read, () => "");
  const [draft, setDraft] = useState<{ text: string; base: string }>();
  const [status, setStatus] = useState("");
  function save() {
    if (!draft) return;
    if (draft.base !== read()) {
      setStatus("다른 창에서 메모가 바뀌었습니다. 작성 중인 글을 복사한 뒤 저장된 글을 확인하세요.");
      return;
    }
    try {
      window.localStorage.setItem(key, draft.text);
      window.dispatchEvent(new Event("insight-library-memo"));
      setDraft(undefined);
      setStatus("이 기기에 저장했습니다.");
    } catch { setStatus("이 기기에 저장할 수 없습니다. 작성한 글을 복사해 보관하세요."); }
  }
  return <section className={s.memo}><label htmlFor="reading-memo">나의 독서 메모</label>
    <p id="memo-location">이 브라우저에 저장됩니다.</p>
    <textarea id="reading-memo" aria-describedby="memo-location" rows={3} value={draft?.text ?? saved}
      onChange={(e) => { setDraft({ text: e.target.value, base: draft?.base ?? saved }); setStatus(""); }} />
    <div><button type="button" onClick={save} disabled={!draft}>메모 저장</button>
      {draft?.base !== undefined && draft.base !== saved &&
        <button type="button" onClick={() => { setDraft(undefined); setStatus(""); }}>저장된 글 보기</button>}
      <span role="status">{status}</span></div>
  </section>;
}

function PaperShelf({ id, title, papers }: { id: string; title: string; papers: LibraryPaper[] }) {
  if (!papers.length) return null;
  return <section className={s.shelf} aria-labelledby={id}>
    <h2 id={id}>{title}</h2>
    <ul className={s.index}>{papers.map((p) => <li key={p.slug}>
      <Link href={paperLink(p.slug)}>
        <div className={s.meta}>{p.topic} <span>·</span> {p.year}</div>
        <h3>{p.title}</h3><p>{p.question}</p>
        <span className={s.publisher}>{p.publisher}</span><ArrowUpRight className={s.corner} size={18} aria-hidden />
      </Link>
    </li>)}</ul>
  </section>;
}

function PaperIndex({ papers }: { papers: LibraryPaper[] }) {
  const institution = papers.filter((p) => p.shelf === "institution");
  const featured = institution[0] ?? papers[0];
  if (!featured) return <p className={s.empty}>아직 등록된 읽기 노트가 없습니다.</p>;
  const excerpt = featured.notes[1] ?? featured.notes[0];
  return <>
    <section className={s.feature} aria-label="먼저 읽을 원문">
      <div>
        <p className={s.meta}>{featured.publisher} <span>·</span> {featured.year} <span>·</span> {featured.topic}</p>
        <h2><Link href={paperLink(featured.slug)}>{featured.question}</Link></h2>
        <p className={s.synopsis}>{featured.summary}</p>
        <Link className={s.read} href={paperLink(featured.slug)}>읽기 노트 열기 <ArrowRight size={16} aria-hidden /></Link>
      </div>
      {excerpt && <aside className={s.margin}>
        <a className={s.folio} href={featured.pdf + "#page=" + excerpt.page} target="_blank" rel="noopener noreferrer">PDF {excerpt.page}쪽 <ArrowUpRight size={14} aria-hidden /></a>
        <h3>{excerpt.label}</h3><p>{excerpt.text}</p>
      </aside>}
    </section>
    <PaperShelf id="shelf-institution" title="기관 연구 원문"
      papers={institution.filter((p) => p.slug !== featured.slug)} />
    <PaperShelf id="shelf-reference" title="참고 논문"
      papers={papers.filter((p) => p.shelf === "reference" && p.slug !== featured.slug)} />
  </>;
}

function PaperNotes({ paper }: { paper: LibraryPaper }) {
  return <article className={s.detail}>
    <Link className={s.back} href={base}><ArrowLeft size={14} aria-hidden /> 전체 원문</Link>
    <div className={s.heading}>
      <p className={s.meta}>{paper.topic} <span>·</span> {paper.year}</p>
      <h2>{paper.title}</h2>
      <p className={s.byline}>{paper.publisher} <span>·</span> {paper.authors}</p>
      <p className={s.standing}>{paper.shelf === "institution" ? "기관 연구" : "참고 논문"} <span>·</span> {paper.standing}</p>
      <div className={s.actions}><External href={paper.pdf}>{paper.credit}</External>
        {paper.url !== paper.pdf && <External href={paper.url}>서지·발행 정보</External>}</div>
    </div>
    <div className={s.reading}>
      <aside className={s.question}><h3>연구 질문</h3><p>{paper.question}</p><div>{paper.summary}</div></aside>
      <div className={s.annotations}><h3>원문에서 확인한 내용</h3>
        {paper.notes.map((n) => <section key={n.page} className={s.note}>
          <a className={s.folio} href={paper.pdf + "#page=" + n.page} target="_blank" rel="noopener noreferrer">PDF {n.page}쪽 <ArrowUpRight size={13} aria-hidden /></a>
          <h4>{n.label}</h4><p>{n.text}</p>
        </section>)}
        <section className={s.takeaway}><h3>Insight에서 검토할 점</h3><p>{paper.takeaway}</p></section>
      </div>
    </div>
    <ReadingMemo key={paper.slug} id={paper.slug} />
  </article>;
}

// Question, then answer (spec 2026-12-10 §5): what the paper asks, what its authors report, then how, its limits and
// where to read on.
const analysisSections = [
  ["question", "Q. 연구 질문"],
  ["finding", "A. 저자가 보고한 결과"],
  ["method_data", "자료와 방법"],
  ["limitation", "자료에 명시된 한계"],
  ["why_read", "읽어볼 대목"],
] as const;

/** The note's reported result as the one-line conclusion; none while review holds it back (spec §4). */
const findingOf = (row: LibraryArrival) => row.analysis?.points.finding?.text.trim() || null;

function analysisLabel(row: LibraryArrival) {
  if (row.analysis) {
    const scope = { abstract: "공개 초록·요약", index_abstract: "학술 색인 초록", page_text: "발행처 웹 본문", pdf_excerpt: "PDF 발췌" }[row.analysis.scope];
    return `${scope} · ${row.analysis.status === "partial" ? "일부 항목 검수 완료" : "AI 노트 작성 완료"}`;
  }
  switch (row.analysis_status) {
    case "review_pending": return "AI 노트와 원문 대조 중";
    case "held": return "근거 확인이 필요한 AI 노트";
    case "source_unavailable": return "분석할 공개 본문·초록 미확인";
    case "provider_unavailable": return "AI 서비스 연결 재확인 중";
    case "billing_wait": return "OpenAI API 결제 비활성으로 분석 대기 중";
    case "subscription_pending": return "Codex 구독으로 분석 또는 검수 대기 중";
    case "api_result_unknown": return "API 응답 확인 대기 중";
    case "budget_wait": return "월 분석 한도에 도달했습니다";
    case "retry_pending": return "AI 분석 다시 시도 예정";
    default: return "AI 읽기 노트 준비 중";
  }
}

function ArrivalAnalysis({ row }: { row: LibraryArrival }) {
  const note = row.analysis;
  const provider = (backend: "api" | "subscription") => backend === "api" ? "OpenAI API" : "Codex 구독";
  return <section className={s.analysis} aria-labelledby="arrival-analysis">
    <h3 id="arrival-analysis">AI 읽기 노트</h3>
    <p>{analysisLabel(row)}{note?.scope === "pdf_excerpt" && ` · ${note.page_count}쪽 중 ${note.sampled_pages}쪽에서 발췌`}</p>
    {note?.draft_backend && note.review_backend &&
      <p>작성 {provider(note.draft_backend)} · 검수 {provider(note.review_backend)}</p>}
    {note && analysisSections.map(([key, label]) => {
      const point = note.points[key];
      if (!point) return null;
      return <section className={s.note} key={key}>
        <h4>{label}</h4><p>{point.text}</p>
        <div className={s.analysisLinks}>
          {note.scope === "abstract" ? <External href={note.url}>발행처 초록·요약</External>
            : note.scope === "index_abstract" ? <External href={note.url}>OpenAlex 초록</External>
            : note.scope === "page_text" ? <External href={note.url}>발행처 웹 본문</External>
            : point.pages.map((page) => <External key={page} href={note.url + "#page=" + page}>PDF {page}쪽</External>)}
        </div>
      </section>;
    })}
  </section>;
}

function ArrivalInfo({ row, source }: { row: LibraryArrival; source?: LibrarySource }) {
  const finding = findingOf(row);
  return <article className={s.detail}>
    <Link className={s.back} href={base + "?section=" + shelves[row.shelf].section}><ArrowLeft size={14} aria-hidden /> {shelves[row.shelf].title}</Link>
    <div className={s.heading}><p className={s.meta}>{source?.name} <span>·</span> {row.issued || "발행일 미제공"}</p>
      <h2>{row.title}</h2>
      {finding && <p className={s.finding} data-testid="library-finding">{finding}</p>}
      {row.authors && <p className={s.byline}>{row.authors}</p>}
      {row.venue && <p className={s.byline}>{row.venue}</p>}
      <div className={s.actions}><External href={row.url}>발행 원문 열기</External>
        {row.pdf && row.pdf !== row.url && <External href={row.pdf}>PDF</External>}
        {row.original && row.original !== row.url && <External href={row.original}>논문 원문</External>}</div>
    </div>
    <ArrivalAnalysis row={row} />
    <dl className={s.record}><dt>서재에 도착한 시각</dt><dd>{kst.format(new Date(row.added))} KST</dd>
      {source && <><dt>수집한 발행 목록</dt><dd><External href={source.url}>{source.name}</External><p>{source.scope}</p></dd></>}
    </dl>
    <ReadingMemo key={row.id} id={row.id} />
  </article>;
}

function Arrivals({ rows, sources, shelf }: { rows: LibraryArrival[]; sources: LibrarySource[]; shelf: LibraryShelf }) {
  const meta = shelves[shelf];
  return <section className={s.collection}>
    <div className={s.sectionHead}><h2>{meta.title}</h2>
      {shelf === "institution" ? <Link href="/actions?tab=alerts"><Bell size={15} aria-hidden /> 이 기기 알림 설정</Link>
        : <span>알림 없이 쌓입니다</span>}</div>
    <p className={s.shelfScope}>{meta.scope}</p>
    {rows.length ? <ul className={s.arrivals}>{rows.map((r) => <li key={r.id}>
      <Link href={paperLink(r.id)}><div className={s.meta}>{sources.find((src) => src.id === r.source)?.name}
        <span>·</span> {r.issued || "발행일 미제공"}{r.backfilled && <><span>·</span><span>최근 원문 보강</span></>}</div>
        <h3>{r.title}</h3>
        {findingOf(r) && <p className={s.findingLine} data-testid="library-finding-line">{findingOf(r)}</p>}
        {r.authors && <p>{r.authors}</p>}
        <span className={s.publisher}>{analysisLabel(r)}</span>
      </Link></li>)}</ul> : <div className={s.empty}><BookOpen size={25} aria-hidden /><h3>새로 도착한 원문이 없습니다</h3>
      <p>{meta.empty}</p>
      <Link href={base + "?section=sources"}>발행처 확인 시각 보기 <ArrowRight size={14} aria-hidden /></Link></div>}
  </section>;
}

function SourceList({ sources }: { sources: LibrarySource[] }) {
  return <ul className={s.sources}>{sources.map((src) => <li key={src.id}>
    <div><h3><External href={src.url}>{src.name}</External></h3><p>{src.scope}</p></div>
    <div className={s.status}>{src.error && <strong><StatusIcon level="warn" size={12} inline />재확인 중</strong>}
      {src.last_success ? <time dateTime={src.last_success}>최근 확인 {kst.format(new Date(src.last_success))}</time> : "첫 확인 대기"}
      {src.listed_count != null && <small>확인 대상 {src.listed_count}편 · 서재 등록 {src.registered_count ?? 0}편</small>}
      {src.latest_issue && <small>목록에서 확인된 최신 발행 {src.latest_issue}</small>}</div>
  </li>)}</ul>;
}

function Sources({ sources }: { sources: LibrarySource[] }) {
  return <section className={s.collection}><div className={s.sectionHead}><h2>확인하는 발행처</h2><span>6시간마다 확인 · 한국 시각</span></div>
    {(["institution", "reference"] as const).map((shelf) => {
      const rows = sources.filter((src) => src.shelf === shelf);
      return rows.length ? <section key={shelf} className={s.sourceGroup} aria-labelledby={"sources-" + shelf}>
        <h3 id={"sources-" + shelf}>{shelf === "institution" ? "기관 연구" : "참고 논문"} <small>{rows.length}곳</small></h3>
        <p className={s.shelfScope}>{shelves[shelf].scope}</p>
        <SourceList sources={rows} />
      </section> : null;
    })}
  </section>;
}

export default function ReadingLibrary({ section, paperId }: { section?: string; paperId?: string }) {
  const { data, error, refetch } = useFetchReadingLibraryQuery(undefined, { refetchOnFocus: true, refetchOnReconnect: true });
  const paper = data?.papers.find((p) => p.slug === paperId);
  const arrival = data?.arrivals.find((p) => p.id === paperId);
  const institution = data?.arrivals.filter((r) => r.shelf === "institution") ?? [];
  const reference = data?.arrivals.filter((r) => r.shelf === "reference") ?? [];
  const active: Tab = paperId ? (arrival ? shelves[arrival.shelf].section : "notes")
    : tabs.some((tab) => tab.key === section) ? section as Tab : "notes";
  const counts = data && { notes: data.papers.length, new: institution.length, reference: reference.length, sources: data.sources.length };
  const latestViewed = !paperId && active === "new" ? institution[0]?.added : undefined;
  useEffect(() => { if (latestViewed) markLibrarySeen(latestViewed); }, [latestViewed]);

  return <div className={s.library}>
    <header className={s.masthead}><h1>연구 서재</h1></header>
    <nav className={s.tabs} aria-label="연구 서재 보기">{tabs.map((tab) =>
      <Link key={tab.key} href={tab.href} aria-current={active === tab.key ? "page" : undefined}>
        {tab.label}{counts && <span className={s.tabCount}>{counts[tab.key]}</span>}
      </Link>)}</nav>
    {error ? <ErrorState message="연구 서재를 불러오지 못했습니다" onRetry={refetch} />
      : !data ? <LoadingState label="원문을 불러오는 중…" />
      : paper ? <PaperNotes paper={paper} />
      : arrival ? <ArrivalInfo row={arrival} source={data.sources.find((src) => src.id === arrival.source)} />
      : paperId ? <div className={s.empty}><h2>이 자료를 찾을 수 없습니다</h2><Link href={base}>전체 원문 보기 <ArrowRight size={14} aria-hidden /></Link></div>
      : active === "sources" ? <Sources sources={data.sources} />
      : active === "new" ? <Arrivals rows={institution} sources={data.sources} shelf="institution" />
      : active === "reference" ? <Arrivals rows={reference} sources={data.sources} shelf="reference" />
      : <PaperIndex papers={data.papers} />}
  </div>;
}
