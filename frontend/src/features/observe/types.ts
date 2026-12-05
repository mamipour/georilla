export type Rates = {
  runs: number;
  active: number;
  not_completed: number;
  mention_rate: number | null;
  citation_rate: number | null;
  searched_rate: number | null;
  visibility_share: number | null;
  openness: number | null;
};

export type QuestionStats = Rates & { targets: Record<string, Rates> };

export type Exposes = Record<"queries" | "retrieved_sources" | "query_to_source" | "citation_positions", boolean | string>;

export type EngineTarget = {
  key: string;
  engine: string;
  label: string;
  model: string;
  configured: boolean;
  verified_live: boolean;
  can_force_search: false | "required" | "asked";
  exposes: Exposes;
};

export type ObservedSource = {
  url: string;
  title: string;
  domain_class: "own" | "competitor" | "third_party" | null;
  retrieved_runs: number;
  cited_runs: number;
};

export type ObservedRun = {
  id: string;
  conversation_id: string;
  status: string;
  created_at: string;
  error_category: string | null;
  mentioned: boolean | null;
  cited: boolean | null;
  searched: boolean | null;
  visibility_share: number | null;
};

export type TargetObservations = Rates & {
  target: string;
  label: string;
  exposes: Exposes | null;
  verified_live: boolean;
  can_force_search: false | "required" | "asked";
  search_forced: boolean;
  other_mode_runs: number;
  calibration_overlap: number | null;
  calibration_missing: "no_simulated_runs" | "no_completed_runs" | "nothing_cited" | null;
  queries: { query: string; runs: number }[];
  sources: ObservedSource[];
  run_list: ObservedRun[];
};

export type QuestionObservations = {
  question_id: string;
  text: string;
  simulated_runs: number;
  queued_today: number;
  targets: TargetObservations[];
};

/** A rate with the count it rests on: "40% (2 of 5 runs)". Never a bare percentage. */
export function rate(value: number | null | undefined, runs: number): string {
  if (value === null || value === undefined || runs === 0) return "–";
  const hits = Math.round(value * runs);
  return `${Math.round(value * 100)}% (${hits} of ${runs})`;
}

export const CLASS_LABEL: Record<string, string> = { own: "Yours", competitor: "Competitor", third_party: "Third party" };
