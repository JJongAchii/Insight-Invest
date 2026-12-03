import { notFound } from "next/navigation";
import { Suspense } from "react";

import LoadingState from "@/components/ui/LoadingState";

import BriefingScreen from "../BriefingScreen";

export default async function Page({ params }: PageProps<"/institutions/[screen]">) {
  const { screen } = await params;
  if (screen !== "overview" && screen !== "topics" && screen !== "firms" && screen !== "forecasts") notFound();
  return (
    <Suspense fallback={<LoadingState label="기관 리서치 화면을 여는 중" />}>
      <BriefingScreen screen={screen} />
    </Suspense>
  );
}
