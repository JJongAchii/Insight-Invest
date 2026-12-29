import Link from "next/link";
import NewsFeed from "./NewsFeed";
import TechFeed from "./TechFeed";
import styles from "../home/marketBriefing.module.css";

export const metadata = { title: "뉴스 · Insight Invest" };

const TABS = [
  { key: "news", label: "주요 뉴스", href: "/news" },
  { key: "tech", label: "테크 피드", href: "/news?tab=tech" },
] as const;

export default async function NewsPage({ searchParams }: PageProps<"/news">) {
  const { item, tab } = await searchParams;
  const active = tab === "tech" ? "tech" : "news";
  return <div className={styles.page}>
    <header className={styles.masthead}>
      <div>
        <h1>뉴스</h1>
        <p>
          {active === "tech" ? "기술 블로그와 커뮤니티에 올라온 새 글입니다. 글을 누르면 원문이 새 창으로 열립니다." : <>
            원문을 확인해 정리한 시장·경제·기업 소식입니다. 긴급으로 분류된 뉴스는 알림을 켠 기기로도 보냅니다.{" "}
            <Link className={styles.textLink} href="/actions?tab=alerts">알림 설정</Link>
          </>}
        </p>
      </div>
    </header>
    <nav className="segmented-control grid w-full grid-cols-2 sm:flex sm:w-fit" aria-label="뉴스 화면">
      {TABS.map(({ key, label, href }) => <Link key={key} href={href} aria-current={key === active ? "page" : undefined}
        className={`rounded-lg px-4 py-2 text-center text-sm font-medium transition-colors ${
          key === active ? "bg-primary-500 text-white" : "text-ink-secondary hover:bg-raised hover:text-ink"}`}>{label}</Link>)}
    </nav>
    {active === "tech" ? <TechFeed /> : <NewsFeed itemId={typeof item === "string" ? item : undefined} />}
  </div>;
}
