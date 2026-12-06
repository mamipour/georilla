export type GapType = "no_page" | "not_retrieved" | "retrieved_not_cited";

export type PathwayRow = {
  id: string;
  status: "open" | "dismissed";
  active: boolean;
  need: { id: string; text: string };
  offering: { id: string; name: string };
  gap_type: GapType;
  relevance: number;
  openness: number | null;
  reach: number;
  score: number;
  questions: number;
  runs: number;
  targets: string[];
  page_url: string | null;
  experiments: number;
};

export type NeedRow = {
  id: string;
  text: string;
  origin: "generated" | "manual";
  offerings: { id: string; name: string; origin: string }[];
  questions: number;
};

export type PathwaysOverview = {
  pathways: PathwayRow[];
  built_at: string | null;
  stale: boolean;
  window_days: number;
  has_competitors: boolean;
  accepted_questions: number;
  unassigned_questions: { id: string; text: string }[];
  needs: NeedRow[];
};

export type EngineEvidence = {
  target: string;
  runs: number;
  cited_runs: number;
  competitor_runs: number;
  latest_run_id: string;
  gap: GapType;
  page_url: string | null;
  page_title: string;
  page_snippet: string;
  page_from: "this_engine" | "other_engine" | "offering" | null;
  queries: string[];
  cited_sources: number;
};

export type PathwayEdge = {
  kind: "question_query" | "query_source" | "answer_source";
  question_id: string;
  target: string;
  from: string;
  to: string;
  runs: number;
  run_id: string | null;
  simulated: boolean;
  title?: string;
  owner?: string;
};

export type PathwayDetail = PathwayRow & {
  detail: {
    questions: { id: string; text: string; basis: "generated" | "assigned" | "inherited"; engines: EngineEvidence[] }[];
    gaps: Partial<Record<GapType, number>>;
    runs: number;
    page_url: string | null;
    waiting_questions: number;
    cited_elsewhere: { question_id: string; target: string; runs: number; cited_runs: number }[];
    link: "generated" | "manual";
    reach_questions: number;
    reach_targets: string[];
  };
  edges: PathwayEdge[];
  offering_summary: string;
  offering_pages: string[];
  experiment_list: { id: string; name: string; status: string; verdict: string | null }[];
  world_ids: string[];
};

export type DraftedRule =
  | { type: "injection"; id: string; url: string; topic: string; title: string; snippet: string; listing: "observed" | "offering" }
  | { type: "mock_page"; id: string; url: string; title: string; outline: boolean }
  | { type: "listing_override"; id: string; url: string; title: string; snippet: string }
  | { type: "page_patch"; id: string; url: string; prompt: string };

export type Opened = {
  pathway_id: string;
  gap_type: GapType;
  world_id: string;
  world_name: string;
  baseline_world_id: string;
  question_ids: string[];
  rules: DraftedRule[];
  name: string;
};

/** What the new-experiment form is given when it is opened from a Pathway. */
export type FromPathway = { pathway: Opened; need: string; offering: string };

export const GAP_LABEL: Record<GapType, string> = {
  no_page: "No page",
  not_retrieved: "Not found",
  retrieved_not_cited: "Found, not cited",
};

export const GAP_HINT: Record<GapType, string> = {
  no_page: "No engine has shown a page of yours for these questions, and the offering lists none.",
  not_retrieved: "You have a page for this, and the engine's search did not bring it back.",
  retrieved_not_cited: "The engine had your page in its search results and cited other sources.",
};

export const GAP_TEST: Record<GapType, string> = {
  no_page: "A new page on your site, put in front of the engine for each question",
  not_retrieved: "Your existing page, put in front of the engine for each question",
  retrieved_not_cited: "A listing that says what your page answers, and a direct answer added to the page",
};

const ENGINE: Record<string, string> = { chatgpt: "ChatGPT", claude: "Claude", perplexity: "Perplexity" };

export function engineName(target: string): string {
  const key = target.split(":")[0];
  return ENGINE[key] ?? key;
}

const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** "ChatGPT", "ChatGPT and Claude", "ChatGPT, Claude and Perplexity". */
export function engineList(targets: string[]): string {
  const names = targets.map(engineName);
  return names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/** "Claude, in 0 of 3 answers" for one engine that left the project out. */
export function uncitedText(engine: Pick<EngineEvidence, "target" | "runs" | "cited_runs">): string {
  return `${engineName(engine.target)} cited you in ${engine.cited_runs} of ${count(engine.runs, "answer")}`;
}

/** How much evidence a Pathway rests on, in words. One answer is said to be one answer. */
export function evidenceText(row: Pick<PathwayRow, "questions" | "runs" | "targets">): string {
  return `${count(row.questions, "question")}, ${count(row.runs, "answer")} on ${engineList(row.targets)}`;
}

export function reachText(detail: PathwayDetail["detail"]): string {
  return `${count(detail.reach_questions, "question")} on ${engineList(detail.reach_targets) || "no engine"}`;
}

/** One line for a rule the server drafted, as it appears before the experiment is saved. */
export function ruleText(rule: DraftedRule): string {
  switch (rule.type) {
    case "injection":
      return `Put ${rule.url} first in results for "${rule.topic}", listed as "${rule.title}"${
        rule.listing === "observed" ? ", the way a live engine was shown it" : ", described from your offering"
      }.`;
    case "mock_page":
      return `A new page at ${rule.url}${rule.outline ? ". It is an outline: write the answer before reading much into a result." : "."}`;
    case "listing_override":
      return `List ${rule.url} with the snippet "${rule.snippet}".`;
    case "page_patch":
      return `Rewrite ${rule.url} when the engine opens it, to answer the questions directly with nothing new added.`;
  }
}
