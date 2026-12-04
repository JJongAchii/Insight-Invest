import { redirect } from "next/navigation";
import ResearchArchive from "./ResearchArchive";

type Query = Record<string, string | string[] | undefined>;

export default async function ResearchPage({ searchParams }: { searchParams: Promise<Query> }) {
  const params = await searchParams;
  const archiveKeys = ["archive", "entry", "filter", "lane", "q", "source", "view"];
  if (archiveKeys.some((key) => key in params)) return <ResearchArchive />;
  redirect("/research/library");
}
