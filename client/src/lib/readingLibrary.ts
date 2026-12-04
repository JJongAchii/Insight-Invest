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
  venue?: string;
  analysis_status?: "review_pending" | "ready" | "partial" | "held" | "source_unavailable"
    | "provider_unavailable" | "budget_wait" | "retry_pending";
  analysis?: LibraryAnalysis;
}

export interface LibraryAnalysis {
  scope: "pdf_excerpt" | "abstract";
  url: string;
  page_count: number;
  sampled_pages: number;
  status: "ready" | "partial";
  points: Partial<Record<"question" | "method_data" | "finding" | "limitation" | "why_read", { text: string; pages: number[] }>>;
}

export interface LibrarySource {
  id: string;
  name: string;
  url: string;
  scope: string;
  last_success: string | null;
  error: string | null;
}

export interface ReadingLibraryResponse {
  papers: LibraryPaper[];
  arrivals: LibraryArrival[];
  sources: LibrarySource[];
}
