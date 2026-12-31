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
  /** Other questions, once per engine, that share its searches or cited pages. Its own are not counted. */
  reach: number;
  score: number;
  questions: number;
  runs: number;
  targets: string[];
  page_url: string | null;
  experiments: number;
  /** Sites the engines cited instead, where a mention could be asked for or posted. */
  other_sites: number;
};

/** A third-party page the engines cited where they did not cite the project. */
export type OtherPage = {
  url: string;
  title: string;
  host: string;
  reach: "post" | "ask" | "no" | "rival" | null;
  runs: number;
  question_ids: string[];
};

export type NeedRow = {
  id: string;
  text: string;
  origin: "generated" | "manual";
  offerings: { id: string; name: string; origin: string }[];
  /** Accepted questions that express the need. */
  questions: number;
  /** Candidates written for the need that still wait for review. */
  candidates: number;
};

export type PathwaysOverview = {
  pathways: PathwayRow[];
  built_at: string | null;
  stale: boolean;
  window_days: number;
  has_competitors: boolean;
  accepted_questions: number;
  unassigned_questions: LooseQuestion[];
  /** Accepted questions a person said express no need. */
  no_need_questions: number;
  need_suggestions: NeedSuggestions;
  needs: NeedRow[];
};

/** An accepted question no pathway can rest on yet. */
export type LooseQuestion = {
  id: string;
  text: string;
  /** A need a model proposed. It counts for nothing until a person accepts it. */
  suggested_need: { id: string; text: string } | null;
  /** The model found no need that fits. */
  no_fit: boolean;
  /** A person said it expresses no need. */
  no_need: boolean;
  /** The needs nearest in meaning, nearest first. They open the list; they decide nothing. */
  closest: string[];
};

/** What proposing needs would take, and the last time it was done. */
export type NeedSuggestions = {
  waiting: number;
  model_calls: number;
  model: string;
  model_configured: boolean;
  job: {
    id: string; status: "queued" | "running" | "done" | "failed"; error: string | null;
    result: { questions?: number; suggested?: number; no_fit?: number } | null;
  } | null;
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

/** One answer a Pathway rests on. `number` is its place on the Question's page, so the two pages agree. */
export type PathwayAnswer = { conversation_id: string; number: number; created_at: string; mentioned: boolean; not_found: boolean };

/** The latest answers one engine gave to one Question, newest first, and how many there are in all. */
export type EngineAnswers = { question_id: string; target: string; total: number; answers: PathwayAnswer[] };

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
  /** For a cited page of someone else's site: whether a mention could be had there. */
  reach?: "post" | "ask" | "no" | "rival" | null;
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
  answers: EngineAnswers[];
  offering_summary: string;
  offering_pages: string[];
  experiment_list: { id: string; name: string; status: string; verdict: string | null }[];
  world_ids: string[];
  /** The first of the other pages, the ones a mention could be had on first. */
  other_pages: OtherPage[];
  other_pages_total: number;
  rewrites: Rewrite[];
  rewrite_model: string;
  model_configured: boolean;
};

export type Rewrite = {
  id: string;
  status: "queued" | "running" | "done" | "failed";
  error: string | null;
  world_id: string | null;
  url: string | null;
  result: {
    kept?: boolean;
    model_calls?: number;
    page_error?: string | null;
    checks?: { ok: boolean; numbers_missing: string[]; numbers_added: string[]; links_missing: string[]; links_added: string[]; names_added: string[] };
  } | null;
};

export type DraftedRule =
  | { type: "injection"; id: string; url: string; topic: string; title: string; snippet: string; listing: "observed" | "offering" }
  | { type: "mock_page"; id: string; url: string; title: string; outline: boolean }
  | { type: "listing_override"; id: string; url: string; title: string; snippet: string }
  | { type: "page_patch"; id: string; url: string; prompt: string };

/** A test that is not one of the three gaps: a mention on a page the engines cite. */
export const MENTION = "mention";

export type Opened = {
  pathway_id: string;
  gap_type: GapType | typeof MENTION;
  world_id: string;
  world_name: string;
  baseline_world_id: string;
  question_ids: string[];
  rules: DraftedRule[];
  name: string;
  /** For a mention: the page to get it on. Nothing is drafted, the form opens for this page. */
  goal: { url: string; title: string; question_ids: string[] } | null;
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

export const MENTION_LABEL = "Get mentioned on a page they cite";
export const MENTION_TEST = "A mention of you on a page the engines already cite. Nothing is drafted: you write what the page would say";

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

const REWRITE_FAILURE: Record<string, string> = {
  page_unreadable: "your page could not be read",
  provider_auth: "the model provider rejected the API key",
  provider_rate_limit: "the model provider's rate limit was reached",
  provider_timeout: "the model took too long",
  provider_unreachable: "the model provider could not be reached",
  provider_rejected: "the model provider refused the request",
  model_not_configured: "no model API key is set on the server",
  interrupted: "the worker stopped before it finished",
  job_error: "something went wrong on the server",
};

/** What became of one drafted rewrite: kept, or what it added or lost that kept it out. */
export function rewriteText(rewrite: Rewrite): string {
  if (rewrite.status === "queued" || rewrite.status === "running") return "Drafting the rewrite…";
  if (rewrite.status === "failed") return `Not drafted: ${REWRITE_FAILURE[rewrite.error ?? ""] ?? rewrite.error ?? "it did not finish"}.`;
  const checks = rewrite.result?.checks;
  if (rewrite.result?.kept) return "The rewrite kept every number and link and added none. It is now the text the engine reads for your page with that change.";
  if (!checks) return "The rewrite was not added.";
  const found = [
    checks.numbers_added.length ? `added the number${checks.numbers_added.length === 1 ? "" : "s"} ${checks.numbers_added.join(", ")}` : "",
    checks.numbers_missing.length ? `dropped the number${checks.numbers_missing.length === 1 ? "" : "s"} ${checks.numbers_missing.join(", ")}` : "",
    checks.links_added.length ? `added ${count(checks.links_added.length, "link")}` : "",
    checks.links_missing.length ? `dropped ${count(checks.links_missing.length, "link")}` : "",
    checks.names_added.length ? `added the name${checks.names_added.length === 1 ? "" : "s"} ${checks.names_added.join(", ")}` : "",
  ].filter(Boolean);
  return `The rewrite was not added: it ${found.length ? found.join("; ") : "came back empty"}.`;
}
