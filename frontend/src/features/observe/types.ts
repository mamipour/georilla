export type Rates = {
  runs: number;
  active: number;
  not_completed: number;
  unconfirmed_mentions: number;
  /** Answers that name the brand only to say the engine could not find it. */
  not_found_mentions?: number;
  mention_rate: number | null;
  citation_rate: number | null;
  searched_rate: number | null;
  visibility_share: number | null;
  openness: number | null;
};

export type QuestionStats = Rates & { other_mode_runs: number; targets: Record<string, Rates> };

export type Exposes = Record<"queries" | "retrieved_sources" | "query_to_source" | "citation_positions", boolean | string>;

export type EngineTarget = {
  key: string;
  engine: string;
  label: string;
  model: string;
  configured: boolean;
  /** Whether the server has a price for this engine's model; without one, runs record no cost. */
  priced?: boolean;
  verified_live: boolean;
  can_force_search: false | "required" | "asked";
  exposes: Exposes;
};

export type ObservedSource = {
  url: string;
  title: string;
  domain_class: "own" | "competitor" | "third_party" | null;
  reach?: Reach | null;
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
  not_found?: boolean;
  cited: boolean | null;
  searched: boolean | null;
  visibility_share: number | null;
  // Null for a run that did not complete.
  searches: number | null;
  cited_sites: number | null;
  competitors: string[] | null;
};

export type TargetObservations = Rates & {
  target: string;
  label: string;
  exposes: Exposes | null;
  verified_live: boolean;
  can_force_search: false | "required" | "asked";
  search_forced: boolean;
  other_mode_runs: number;
  trend: {
    date: string;
    runs: number;
    searched_rate: number | null;
    mention_rate: number | null;
    citation_rate: number | null;
    visibility_share: number | null;
    openness: number | null;
  }[];
  queries: { query: string; runs: number }[];
  sources: ObservedSource[];
  run_list: ObservedRun[];
};

export type QuestionObservations = {
  question_id: string;
  text: string;
  has_competitors: boolean;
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

type Reach = "post" | "ask" | "no" | "rival";
const REACH: Record<Reach, string> = { post: "Can post yourself", ask: "Can ask", no: "Out of reach", rival: "Sells a rival product" };

/** Whose a source is. Someone else's site says whether a mention could be had there. */
export function whoseText(owner: string | null | undefined, reach: Reach | null | undefined): string {
  if (owner === "own" || owner === "competitor") return CLASS_LABEL[owner];
  return reach ? REACH[reach] : "Not sorted";
}

/** The pill's classes for it: yours and a competitor's keep their coloured edge, a reachable site gets one. */
export function whoseClass(owner: string | null | undefined, reach: Reach | null | undefined): string {
  if (owner === "own" || owner === "competitor") return `class-pill class-pill-${owner}`;
  return `reach reach-${reach ?? "none"}`;
}

export type QuestionRef = { id: string; text: string };

type SourceCounts = {
  domain: string;
  domain_class: "own" | "competitor" | "third_party" | null;
  retrieved_runs: number;
  cited_runs: number;
  question_count: number;
  questions: QuestionRef[];
  /** Whether a mention could be had on the site. Only a third party's site has one; null is not sorted. */
  reach: Reach | null;
  /** What the label rests on: the site's name, a person, or a model that went by the name and page
   *  titles alone ("model"), read the home page ("model_page") or could not read it ("model_unread"). */
  reach_source: "name" | "model" | "model_page" | "model_unread" | "manual" | null;
  /** The model's short reason, when it gave the label. */
  reach_reason: string | null;
  /** The Competitor whose name the site carries, when that is why it reads as a rival. */
  reach_competitor: { id: string; name: string } | null;
  /** Every question whose answers cited it. */
  question_ids: string[];
};

/** What sorting the unsorted sites would take, and the last sort. */
export type SitesStatus = {
  unsorted: number;
  model_calls: number;
  /** Sites a model sorted from their names and page titles alone, which can be sorted again with the home page read. */
  recheck: number;
  recheck_model_calls: number;
  /** Cited sites that sell a rival product and are not yet a competitor's own. One that carries a
   *  competitor's name would join it; any other would become a new competitor under the name given. */
  competitor_sites: { host: string; competitor_id: string | null; competitor_name: string; new: boolean }[];
  model: string;
  model_configured: boolean;
  job: {
    id: string; status: "queued" | "running" | "done" | "failed"; error: string | null; recheck: boolean;
    result: { sorted?: number; sites?: number; home_pages?: number } | null;
  } | null;
};
export type SourceDomain = SourceCounts & { pages: number };
export type SourcePage = SourceCounts & { url: string; title: string };

export type ProjectSources = {
  days: number | null;
  runs: number;
  other_mode_runs: number;
  search_forced: boolean;
  domain_count: number;
  page_count: number;
  cited_domains_by_class: Record<"own" | "competitor" | "third_party", number>;
  domains: SourceDomain[];
  pages: SourcePage[];
};

export type Waiting =
  | { kind: "add_questions" | "no_engine_key" | "add_competitors" }
  | { kind: "observe_questions" | "observe_again"; count: number }
  | { kind: "review_candidates" | "choose_needs"; count: number }
  | { kind: "observation_failures"; count: number; category: string }
  | { kind: "start_experiment" | "record_shipped_change"; experiment_id: string; name: string }
  | { kind: "schedule_off_while_tracking"; count: number }
  | { kind: "read_result"; experiment_id: string; name: string; verdict: string | null };

export type ProjectHome = {
  project_id: string;
  name: string;
  questions: {
    tracked: number;
    candidates: number;
    observed: number;
    observed_other_setting_only: number;
    open_ground: number | null;
    competitors: number;
  };
  pathways: number;
  experiments: { draft: number; running: number; finished: number };
  outcomes: { tracked: number; awaiting: number };
  observation: {
    engines: string[];
    active_runs: number;
    runs_today: number;
    daily_run_cap: number;
    cost_today: number | null;
    runs_without_cost_today: number;
    schedule_enabled: boolean;
    next_observation_at: string | null;
    search_forced: boolean;
  };
  waiting: Waiting[];
};

export type ExperimentCalibration = {
  experiment_id: string;
  measured_questions: number;
  overlap: number | null;
  live_also_simulated: number | null;
  questions: {
    question_id: string;
    text: string;
    baseline_runs: number;
    live_runs: number;
    overlap: number | null;
    shared: string[];
    missing: "no_baseline_runs" | "not_observed" | "engine_cited_nothing" | "simulator_cited_nothing" | null;
  }[];
};

export type RunObservation = {
  run_id: string;
  status: string;
  target: string | null;
  label: string | null;
  model: string | null;
  forced_search: boolean;
  extractor_version: string | null;
  received_at: string | null;
  queries: string[];
  mentions: { kind: "brand" | "competitor"; name: string; position: number; names: string[] }[];
  mention_checks: { kind: string; name: string; matched: string; confirmed: boolean | null }[];
  sources: {
    number: number;
    url: string;
    title: string;
    domain_class: "own" | "competitor" | "third_party" | null;
    reach?: Reach | null;
    cited: boolean;
    retrieved_by: string | null;
  }[];
  has_raw: boolean;
  raw?: unknown;
};
