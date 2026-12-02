import PageHeader from "@/components/ui/PageHeader";

import InstitutionsStatusLine from "./InstitutionsStatusLine";

const SCREENS = [
  { key: "overview", label: "한눈에" },
  { key: "topics", label: "주제" },
  { key: "firms", label: "기관" },
  { key: "forecasts", label: "전망" },
  { key: "library", label: "자료" },
] as const;

export default function InstitutionsHeader({
  active,
  actions,
}: {
  active: "library";
  actions?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        eyebrow="Institutional research"
        title="기관 리서치"
        description="미국 금융사가 정기적으로 내는 시황·전략·전망의 원문을 모아 찾고, 열고, 읽습니다."
        meta={<InstitutionsStatusLine />}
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
