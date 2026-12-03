import type { Metadata } from "next";
import ReadingLibrary from "./ReadingLibrary";

export const metadata: Metadata = { title: "연구 서재 · Insight Invest" };

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<{ section?: string; paper?: string }>;
}) {
  const { section, paper } = await searchParams;
  return <ReadingLibrary section={section} paperId={paper} />;
}
