export type ResearchState =
  | "idle"
  | "classifying"
  | "searching"
  | "planning"
  | "crawling"
  | "synthesizing"
  | "complete"
  | "error";

export type ResearchDepth = "quick" | "deep";
export type ResearchModelPreference = "primary" | "fallback";

export interface ResearchSource {
  id: string;
  title: string;
  url: string;
  domain: string;
  tier: "primary" | "reputable" | "other";
  fetched: boolean;
  document_id?: string;
  chunk_id?: string;
  version?: number;
  page?: number | null;
  section?: string;
  published_at?: string | null;
  excerpt?: string;
  snippet?: string;
  location?: string;
  redacted?: boolean;
}

export interface ResearchEvent {
  id: string;
  message: string;
  time: string;
  state: ResearchState;
}

export interface ResearchApiEvent {
  type: "progress" | "report" | "error";
  message?: string;
  markdown?: string;
  report?: {
    analysis?: ReportAnalysis;
    query?: string;
    sources?: ResearchSource[];
    stats?: ResearchStats;
  };
}

export interface ResearchStats {
  searches: number;
  claims: number;
  claims_verified: number;
  sources_supplied?: number;
  sources_cited?: number;
  documents_cited?: number;
  web_sources_cited?: number;
  open_gaps?: number;
  document_passages?: number;
  web_sources?: number;
  conflict_flags?: number;
  model_calls?: number;
  input_tokens?: number | null;
  output_tokens?: number | null;
  retry_count?: number;
}

export interface NotebookReport {
  analysis?: ReportAnalysis;
  id: string;
  title: string;
  query: string;
  created: string;
  markdown: string;
  sources: ResearchSource[];
  stats?: ResearchStats;
  findings?: { claim: string; source_ids: string[]; verified: boolean; quote?: string | null }[];
  sample?: boolean;
}

export interface ClaimReview {
  claimId: string; claim: string; line: number; sources: string[]; quote: string;
  status: "weak" | "contested" | "verified"; opposingSources: string[]; criticNote: string;
}
export interface ReportAnalysis {
  version: number; provider: string; reviews: ClaimReview[];
  delta: {kind:"updates"|"confirms"|"contradicts";fileSource:string;webSource:string;fileClaim:string;webClaim:string}[] | null;
}
