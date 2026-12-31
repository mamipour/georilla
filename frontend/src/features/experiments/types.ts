export type Question = {
  id: string;
  text: string;
  origin: string;                      // manual | seeded | generated | mined
  status: string;                      // candidate | accepted | rejected
  tags: string[];
  directness: "direct" | "adjacent" | "indirect" | null;
  need: { id: string; text: string; offering_id: string | null } | null;
  /** A need a model proposed for it, not yet accepted. */
  suggested_need?: { id: string; text: string; offering_id: string | null } | null;
  parent: { id: string; text: string } | null;
  created_at: string;
};

export type World = { id: string; name: string; is_default?: boolean; archived_at: string | null };

export type Verdict = "supported" | "inconclusive" | "not_supported" | "no_verdict";

export type MetricResult = {
  baseline: number;
  treatment: number;
  difference: number;
  low: number | null;
  high: number | null;
  verdict: Verdict;
  reason: string;
};

export type ConditionCell = {
  runs: number;
  run_ids: string[];
  conversation_ids: string[];
  values: number[];
  visibility_share: number | null;
  citation_rate: number | null;
  mention_rate: number | null;
};

export type QuestionResult = {
  question_id: string;
  text: string;
  baseline: ConditionCell;
  treatment: ConditionCell;
  difference: number | null;
};

export type Progress = { total: number; completed: number; active: number; not_completed: number; expected: number };

export type Metric = "visibility_share" | "citation_rate" | "mention_rate";

export const METRIC_LABEL: Record<Metric, string> = {
  visibility_share: "Visibility share",
  citation_rate: "Citation rate",
  mention_rate: "Mention rate",
};

export type ExperimentResult = {
  metrics: Record<Metric, MetricResult>;
  questions: QuestionResult[];
  runs: Progress;
  checks: {
    pinned_queries: number;
    treatment_runs: number;
    treatment_runs_with_rule: number;
    failed_steps: number;
    effort_ignored_runs?: number;
  };
  tokens: { prompt: number; completion: number };
  cost: number | null;
};

export type Experiment = {
  id: string;
  project_id: string;
  name: string;
  hypothesis: string;
  status: "draft" | "running" | "finished" | "stopped";
  stop_reason: string | null;
  baseline_world_id: string;
  treatment_world_id: string;
  /** The treatment's rules by kind: recorded at the start, live while a draft. */
  change?: { injections: number; overrides: number; page_patches: number; mock_pages: number };
  question_ids: string[];
  target_pages: string[];
  n: number;
  model: string;
  effort: string;
  verdict: Verdict | null;
  /** The figure the verdict rests on: being named, when the change touches only other sites' pages. */
  judged_on?: Metric;
  /** Pages the change shows on both sides, as they read today. */
  pages_on_both_sides?: number;
  progress: Progress;
  result: ExperimentResult | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
};

export const STATUS_WORD: Record<Experiment["status"], string> = {
  draft: "Draft",
  running: "Running",
  finished: "Finished",
  stopped: "Stopped",
};

/** The verdict as an action, with the statistic left to the rows below it. */
export function verdictLabel(verdict: Verdict | null, reason = ""): string {
  if (verdict === "supported") return "Supported: ship it";
  if (verdict === "inconclusive") return "Inconclusive: run more";
  if (verdict === "not_supported") return "Not supported: drop it";
  if (reason === "too_few_questions") return "No verdict: fewer than five questions";
  if (reason === "missing_runs") return "No verdict: some runs did not complete";
  return "No verdict yet";
}

export function verdictTone(verdict: Verdict | null): string {
  if (verdict === "supported") return "verdict-good";
  if (verdict === "not_supported") return "verdict-bad";
  if (verdict === "inconclusive") return "verdict-warn";
  return "verdict-flat";
}

export function percent(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "–";
  return `${(value * 100).toFixed(digits)}%`;
}

export function signedPoints(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "–";
  const points = value * 100;
  const text = Math.abs(points) < 0.05 ? "0.0" : points.toFixed(1);
  return `${points > 0.05 ? "+" : ""}${text} pts`;
}
