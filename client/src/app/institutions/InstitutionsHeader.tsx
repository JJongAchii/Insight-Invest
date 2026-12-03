import Link from "next/link";

import PageHeader from "@/components/ui/PageHeader";

import InstitutionsStatusLine from "./InstitutionsStatusLine";

const SCREENS = [
  { key: "overview", label: "한눈에", href: "/institutions/overview" },
  { key: "topics", label: "주제", href: "/institutions/topics" },
  { key: "firms", label: "기관", href: "/institutions/firms" },
  { key: "forecasts", label: "전망", href: "/institutions/forecasts" },
  { key: "library", label: "자료", href: "/institutions" },
] as const;

export type InstitutionScreen = (typeof SCREENS)[number]["key"];

export default function InstitutionsHeader({
  active,
  actions,
}: {
  active: InstitutionScreen;
  actions?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        eyebrow="Institutional research"
        title="기관 리서치"
        description="기관별 시장 시각과 전망을 비교하고 원문을 읽습니다."
        meta={<InstitutionsStatusLine />}
        actions={actions}
      />
      {/* Phones: five equal cells so the current screen is never scrolled out of view. */}
      <nav
        className="segmented-control grid w-full grid-cols-5 sm:flex sm:w-fit"
        aria-label="기관 리서치 화면"
      >
        {SCREENS.map((screen) => (
          <Link
            key={screen.key}
            href={screen.href}
            aria-current={screen.key === active ? "page" : undefined}
            className={`rounded-lg px-1 py-2 text-center text-sm font-medium transition-colors sm:px-4 ${
              screen.key === active ? "bg-primary-500 text-white" : "text-ink-secondary hover:bg-raised hover:text-ink"
            }`}
          >
            {screen.label}
          </Link>
        ))}
      </nav>
    </div>
  );
}
