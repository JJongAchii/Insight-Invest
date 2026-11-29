import type { InstitutionTextStatus } from "@/state/api";

const KST = new Intl.DateTimeFormat("en-US", {
  timeZone: "Asia/Seoul",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

/** KST date or time for collector timestamps (UTC ISO) and issue dates (YYYY-MM-DD). */
export function formatKst(
  iso: string | null | undefined,
  mode: "date" | "datetime" | "full",
): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  const p = Object.fromEntries(KST.formatToParts(date).map((part) => [part.type, part.value]));
  if (mode === "date") return `${p.year}.${p.month}.${p.day}`;
  if (mode === "datetime") return `${p.month}/${p.day} ${p.hour}:${p.minute}`;
  return `${p.year}.${p.month}.${p.day} ${p.hour}:${p.minute}`;
}

export function formatLabel(format: string): string {
  return format.toUpperCase();
}

export function formatBytes(bytes: number | null | undefined): string {
  if (!bytes) return "—";
  if (bytes < 1_000_000) return `${Math.max(1, Math.round(bytes / 1000))}KB`;
  return `${(bytes / 1_000_000).toFixed(1)}MB`;
}

export const TEXT_STATUS_COPY: Record<Exclude<InstitutionTextStatus, "ok">, string> = {
  pending:
    "본문을 아직 뽑지 않았습니다. 다음 정리(최대 10분) 뒤에 다시 확인하세요. 수집본은 지금 열 수 있습니다.",
  encrypted: "암호가 걸린 PDF라 본문을 뽑지 못했습니다. 수집본은 그대로 열 수 있습니다.",
  empty: "이 파일에는 뽑을 수 있는 글자가 없습니다(그림·차트 위주). 수집본으로 보세요.",
  failed: "본문을 뽑다가 실패했습니다({error}). 수집본으로 보세요.",
  unsupported: "이 형식은 아직 본문을 뽑지 않습니다. 원문이나 수집본으로 보세요.",
};

export function textStatusMessage(
  status: Exclude<InstitutionTextStatus, "ok">,
  error?: string,
): string {
  return TEXT_STATUS_COPY[status].replace("{error}", error?.trim() || "원인 미상");
}

/** Second line of a document: firm · division · series, without repeating the same name. */
export function documentByline(item: {
  firm: string;
  division: string;
  series_title: string;
  title: string;
}): string {
  const parts = [item.firm, item.division, item.series_title].filter(Boolean);
  const unique = parts.filter((part, index) => parts.indexOf(part) === index);
  return unique.join(" · ");
}

/** RTK Query error for an unknown document (the API answers 404). */
export function isNotFound(error: unknown): boolean {
  return typeof error === "object" && error !== null && "status" in error && error.status === 404;
}
