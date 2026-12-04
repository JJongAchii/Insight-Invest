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
