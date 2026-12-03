import {
  BellRing,
  BookOpenText,
  BriefcaseBusiness,
  CalendarDays,
  ChartNoAxesCombined,
  FlaskConical,
  Globe2,
  Landmark,
  LayoutDashboard,
  Newspaper,
  NotebookPen,
  Rocket,
  Search,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";

export interface NavigationItem {
  href: string;
  label: string;
  hint: string;
  mobileLabel?: string;
  icon: LucideIcon;
  activePrefixes?: string[];
  badge?: "actions" | "research" | "news";
}

export const dailyNavigation: NavigationItem[] = [
  {
    href: "/home",
    label: "시장 브리핑",
    hint: "장중 해설 · 아침과 마감",
    mobileLabel: "브리핑",
    icon: LayoutDashboard,
  },
  { href: "/ipo", label: "공모주 신호", hint: "상장일 매수·매도 신호", mobileLabel: "공모주", icon: Rocket },
  {
    href: "/news",
    label: "주요 뉴스",
    hint: "경제 · 세계 · 공시",
    mobileLabel: "뉴스",
    icon: Newspaper,
    badge: "news",
  },
];

export const marketNavigation: NavigationItem[] = [
  {
    href: "/insight",
    label: "한국 시장",
    hint: "지수 · 수급 · 섹터",
    mobileLabel: "한국 시장",
    icon: ChartNoAxesCombined,
  },
  {
    href: "/regime",
    label: "경제 · 매크로",
    hint: "금리 · 물가 · 경기 국면",
    mobileLabel: "경제",
    icon: Globe2,
  },
  {
    href: "/research/library",
    activePrefixes: ["/research"],
    label: "연구 서재",
    hint: "기관 원문 · 읽기 노트",
    icon: BookOpenText,
    badge: "research",
  },
  {
    href: "/institutions/overview",
    label: "기관 리서치",
    hint: "기관 시각 · 전망 · 원문",
    activePrefixes: ["/institutions"],
    icon: Landmark,
  },
  {
    href: "/stocksearch",
    label: "종목 탐색",
    hint: "검색 · 비교 · 기업 분석",
    icon: Search,
    activePrefixes: ["/stock/"],
  },
  {
    href: "/earnings",
    label: "실적 일정",
    hint: "주요 기업 발표와 결과",
    icon: CalendarDays,
  },
];

export const personalNavigation: NavigationItem[] = [
  {
    href: "/portfolio",
    label: "포트폴리오",
    hint: "",
    icon: BriefcaseBusiness,
    activePrefixes: ["/optimization"],
  },
  {
    href: "/actions",
    label: "검토 알림",
    hint: "",
    icon: BellRing,
    badge: "actions",
  },
  { href: "/journal", label: "판단 기록", hint: "", icon: NotebookPen },
  {
    href: "/backtest/strategy_list",
    label: "백테스트",
    hint: "",
    icon: FlaskConical,
    activePrefixes: ["/backtest"],
  },
];

export const isActiveRoute = (
  pathname: string,
  href: string,
  activePrefixes: string[] = [],
) =>
  pathname === href ||
  pathname.startsWith(`${href}/`) ||
  activePrefixes.some((prefix) => pathname.startsWith(prefix)) ||
  (pathname === "/" && href === "/home");
