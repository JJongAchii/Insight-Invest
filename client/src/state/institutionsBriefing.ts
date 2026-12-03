import { api } from "./api";

export type Horizon = "tactical" | "strategic";
export interface BriefingFilters {
  horizon: Horizon;
  korea: boolean;
}

export interface BriefingStatus {
  state: "ready" | "awaiting" | "updating";
  generated_at: string | null;
}

export interface BriefingDoc {
  doc_id: string;
  firm: string;
  division: string;
  title: string;
  series_title: string;
  format: string;
  first_seen_at: string;
  date: string;
}

export interface Evidence {
  page: number;
  text: string;
}

export interface BriefingView {
  doc: BriefingDoc;
  topic: string;
  topic_name: string;
  stance: string;
  stance_index: number;
  reason: string;
  evidence: Evidence[];
  house: boolean;
  stale?: boolean;
  representative?: boolean;
}

export interface BriefingTopic {
  id: string;
  name: string;
  stances: string[];
  points: BriefingView[];
  counts: number[];
  agreement: "consensus" | "disagreement" | null;
  firm_count: number;
  changes: number;
  last_change_at: string | null;
}

export interface BriefingForecast {
  doc: BriefingDoc;
  variable: string;
  variable_name: string;
  period: string;
  basis: string;
  value: number;
  value_high: number | null;
  unit: string;
  house: boolean;
  evidence: Evidence[];
}

export interface BriefingChange<T> {
  before: T | null;
  after: T;
}

export interface BriefingOverview extends BriefingStatus {
  topics: BriefingTopic[];
  view_changes: BriefingChange<BriefingView>[];
  forecast_changes: BriefingChange<BriefingForecast>[];
  recent: BriefingDoc[];
  korea: { text: string; evidence: Evidence[]; doc: BriefingDoc }[];
}

interface BriefingTopics extends BriefingStatus {
  topics: BriefingTopic[];
}

export interface BriefingTopicDetail extends BriefingStatus {
  topic: BriefingTopic;
  views: BriefingView[];
  opinions: BriefingView[];
  changes: BriefingChange<BriefingView>[];
  forecasts: BriefingForecast[];
  recent: BriefingDoc[];
}

interface BriefingFirms extends BriefingStatus {
  firms: { name: string; latest: string; view_count: number; issue_count: number }[];
}

export interface BriefingFirmDetail extends BriefingStatus {
  name: string;
  primary_division: string | null;
  views: BriefingView[];
  changes: BriefingChange<BriefingView>[];
  forecasts: BriefingForecast[];
  recent: BriefingDoc[];
  series: { id: string; title: string; division: string; latest: string; status: string | null; channel: string | null }[];
}

export interface BriefingForecasts extends BriefingStatus {
  variable: string | null;
  variables: { id: string; name: string; available: boolean }[];
  groups: {
    period: string;
    basis: string;
    unit: string;
    median: number | null;
    min: number;
    max: number;
    items: BriefingForecast[];
  }[];
  other: BriefingForecast[];
  changes: BriefingChange<BriefingForecast>[];
}

const briefingApi = api.injectEndpoints({
  endpoints: (builder) => ({
    fetchInstitutionsOverview: builder.query<BriefingOverview, BriefingFilters>({
      query: (params) => ({ url: "/institutions/overview", params }),
    }),
    fetchInstitutionsTopics: builder.query<BriefingTopics, BriefingFilters>({
      query: (params) => ({ url: "/institutions/topics", params }),
    }),
    fetchInstitutionsTopic: builder.query<BriefingTopicDetail, BriefingFilters & { topic: string }>({
      query: ({ topic, ...params }) => ({ url: `/institutions/topics/${encodeURIComponent(topic)}`, params }),
    }),
    fetchInstitutionsFirms: builder.query<BriefingFirms, BriefingFilters>({
      query: (params) => ({ url: "/institutions/firms", params }),
    }),
    fetchInstitutionsFirm: builder.query<BriefingFirmDetail, BriefingFilters & { firm: string }>({
      query: ({ firm, ...params }) => ({ url: `/institutions/firms/${encodeURIComponent(firm)}`, params }),
    }),
    fetchInstitutionsForecasts: builder.query<BriefingForecasts, { variable?: string; korea: boolean }>({
      query: (params) => ({ url: "/institutions/forecasts", params }),
    }),
  }),
});

export const {
  useFetchInstitutionsOverviewQuery,
  useFetchInstitutionsTopicsQuery,
  useFetchInstitutionsTopicQuery,
  useFetchInstitutionsFirmsQuery,
  useFetchInstitutionsFirmQuery,
  useFetchInstitutionsForecastsQuery,
} = briefingApi;
