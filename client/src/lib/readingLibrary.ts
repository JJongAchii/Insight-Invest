export interface LibraryPaper {
  slug: string;
  title: string;
  publisher: string;
  authors: string;
  year: string;
  topic: string;
  url: string;
  pdf: string;
  credit: string;
  question: string;
  summary: string;
  notes: { page: number; label: string; text: string }[];
  takeaway: string;
}

export interface LibraryArrival {
  id: string;
  source: string;
  title: string;
  url: string;
  pdf?: string;
  original?: string;
  authors: string;
  issued: string;
  added: string;
  backfilled?: boolean;
  venue?: string;
  analysis_status?: "review_pending" | "ready" | "partial" | "held" | "source_unavailable"
    | "provider_unavailable" | "billing_wait" | "budget_wait" | "retry_pending"
    | "subscription_pending" | "api_result_unknown";
  analysis?: LibraryAnalysis;
}

export interface LibraryAnalysis {
  scope: "pdf_excerpt" | "abstract";
  url: string;
  page_count: number;
  sampled_pages: number;
  status: "ready" | "partial";
  draft_backend?: "api" | "subscription";
  review_backend?: "api" | "subscription";
  points: Partial<Record<"question" | "method_data" | "finding" | "limitation" | "why_read", { text: string; pages: number[] }>>;
}

export interface LibrarySource {
  id: string;
  name: string;
  url: string;
  scope: string;
  last_success: string | null;
  error: string | null;
  listed_count?: number | null;
  registered_count?: number;
  latest_issue?: string | null;
}

export interface ReadingLibraryResponse {
  papers: LibraryPaper[];
  arrivals: LibraryArrival[];
  sources: LibrarySource[];
}
