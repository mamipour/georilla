import { signedPoints, type Verdict } from "@/features/experiments/types";

export type Grade = "verified" | "resolved_unattributed" | "unchanged" | "unobservable";
export type GradedMetric = "visibility_share" | "citation_rate";

export type CellDetail = {
  before: { start: string; end: string; days: number };
  after: { start: string; end: string; days: number };
  questions: { question_id: string; before_runs: number; after_runs: number; before: number | null; after: number | null }[];
  min_runs: number;
  min_days: number;
  other_setting_runs: number;
  target_pages: string[];
};

/** One checkpoint of one engine: not due yet, due, or graded. */
export type Cell = {
  days: number;
  due_on: string;
  state: "waiting" | "settling" | "due" | "graded";
  days_left?: number;
  grade?: Grade;
  reason?: string | null;
  direction?: "up" | "down" | "flat" | null;
  metric?: GradedMetric;
  predicted?: boolean;
  before_rate?: number | null;
  after_rate?: number | null;
  difference?: number | null;
  low?: number | null;
  high?: number | null;
  before_runs?: number;
  after_runs?: number;
  graded_at?: string;
  detail?: CellDetail;
};

export type Predicted = {
  baseline: number | null;
  treatment: number | null;
  difference: number | null;
  low: number | null;
  high: number | null;
  verdict: Verdict | null;
};
export type Prediction = Record<GradedMetric, Predicted>;

export type Target = { key: string; engine: string; label: string; metric: GradedMetric };
export type HitRate = Target & { verified: number; judged: number; unobservable: number; waiting: number };

export type ShippedChange = {
  id?: string;
  kind?: "shipped" | "withdrawn";
  url: string | null;
  applied_on: string | null;
  note?: string;
  created_at?: string;
};

export type Schedule = {
  enabled: boolean;
  k: number;
  targets: string[];
  next_observation_at: string | null;
  daily_run_cap: number;
  search_forced: boolean;
  runs_per_day: number;
  /** Runs the schedule queues each day for every tracked question of the project, before the daily limit. */
  project_runs_per_day: number;
};

/** One day of live answers on one engine: the rate over every answer of that day. */
export type TrendDay = { date: string; value: number; runs: number };

export type OutcomeRow = {
  id?: string;
  name: string;
  finished_at: string;
  questions: number;
  prediction: Prediction;
  supported_metrics: GradedMetric[];
  shipped_change: ShippedChange | null;
  reference_date: string;
  cells: Record<string, Cell[]>;
  /** Live rate per day on the metric each engine is graded on, over the days the checkpoints read. */
  trend?: Record<string, TrendDay[]>;
  trend_start?: string;
  trend_end?: string;
};

export type OutcomesSummary = {
  targets: Target[];
  hit_rate: HitRate[];
  experiments: OutcomeRow[];
  checkpoints: number[];
  before_days: number;
  after_days: number;
};

export type OutcomesOverview = OutcomesSummary & { project_id: string; schedule: Schedule; due: number };

export type Coverage = { start: string; end: string; runs: number; days: number; questions_short: number; enough: boolean };
export type TrendPoint = { date: string; runs: number; visibility_share: number; citation_rate: number; mention_rate: number };

export type OutcomeDetail = {
  experiment: {
    id: string;
    project_id: string;
    name: string;
    hypothesis: string;
    finished_at: string;
    questions: { id: string; text: string }[];
    target_pages: string[];
  };
  prediction: Prediction;
  supported_metrics: GradedMetric[];
  shipped_change: ShippedChange | null;
  reference_date: string;
  track: string;
  ledger: ShippedChange[];
  schedule: Schedule;
  targets: (Target & { predicted: boolean; checkpoints: Cell[]; coverage: Coverage; trend: TrendPoint[] })[];
  other_setting_runs: number;
  earlier_grades: {
    target: string;
    engine: string;
    days: number;
    reference_date: string;
    attributed: boolean;
    grade: Grade;
    metric: GradedMetric;
    difference: number | null;
    graded_at: string;
  }[];
  due: number;
  checkpoints: number[];
  before_days: number;
  after_days: number;
  min_runs: number;
  min_days: number;
};

export type Tracking = {
  applied_on: string;
  schedule: Schedule;
  targets: (Target & { coverage: Coverage })[];
  first_checkpoint_on: string;
  min_runs: number;
  min_days: number;
  before_days: number;
};

export type ShareLink = {
  id: string;
  kind: "experiment" | "outcomes";
  experiment_id: string | null;
  experiment_name: string | null;
  created_at: string;
  expires_at: string;
  revoked_at: string | null;
  opened_count: number;
  last_opened_at: string | null;
  state: "active" | "expired" | "revoked";
  token?: string;
};

export type SharedExperiment = {
  name: string;
  hypothesis: string;
  status: string;
  verdict: Verdict | null;
  stop_reason: string | null;
  n: number;
  finished_at: string | null;
  metrics: Record<string, { baseline: number; treatment: number; difference: number; low: number | null; high: number | null; verdict: Verdict; reason: string }>;
  questions: {
    text: string;
    difference: number | null;
    baseline: { runs: number | null; visibility_share: number | null; citation_rate: number | null; mention_rate: number | null };
    treatment: { runs: number | null; visibility_share: number | null; citation_rate: number | null; mention_rate: number | null };
  }[];
  runs: { expected: number | null; completed: number | null };
};

export type Shared = { project: string; as_of: string; expires_at: string; fixture?: boolean } & (
  | { kind: "experiment"; experiment: SharedExperiment }
  | { kind: "outcomes"; outcomes: OutcomesSummary }
);

// The interface, the API and the spec use the same words for a grade.
export const GRADE_LABEL: Record<Grade, string> = {
  verified: "Verified",
  resolved_unattributed: "Resolved unattributed",
  unchanged: "Unchanged",
  unobservable: "Unobservable",
};

export const GRADE_HINT: Record<Grade, string> = {
  verified: "The metric rose after the shipped change, and the 95% interval of the rise lies above zero.",
  resolved_unattributed: "The metric rose, but no shipped change is on record, so the rise cannot be tied to one.",
  unchanged: "The engine answered and the metric did not rise.",
  unobservable: "One of the two windows holds too few live answers to judge.",
};

export const METRIC_NAME: Record<GradedMetric, string> = {
  visibility_share: "Visibility share",
  citation_rate: "Citation rate",
};

const REASON: Record<string, string> = {
  no_answers: "No live answers in either window.",
  too_few_answers: "At least one question has too few live answers in one of the two windows.",
  too_few_days: "The answers in one window were made on too few days.",
  too_few_questions: "Fewer than five questions could be compared.",
};

export function reasonText(reason: string | null | undefined): string {
  return REASON[reason ?? ""] ?? "Too few live answers to judge.";
}

const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? "" : "s"}`;

/** A date the server sends as YYYY-MM-DD, shown without shifting it into the reader's time zone. */
export function dayText(day: string | null | undefined): string {
  if (!day) return "–";
  const parsed = new Date(`${day.slice(0, 10)}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return day;
  return parsed.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

/** What a checkpoint cell says in one line. */
export function cellText(cell: Cell): string {
  if (cell.state === "graded" && cell.grade) return GRADE_LABEL[cell.grade];
  if (cell.state === "waiting") return `Checkpoint in ${plural(cell.days_left ?? 1, "day")}`;
  if (cell.state === "settling") return "Waiting for the last answers";
  return "Grading";
}

/** The live change behind a graded cell, or why there is none. */
export function cellNote(cell: Cell): string {
  if (cell.state !== "graded") return `Due ${dayText(cell.due_on)}`;
  if (cell.grade === "unobservable") return reasonText(cell.reason);
  const fell = cell.direction === "down" ? ", a fall" : "";
  return `Live ${signedPoints(cell.difference)}${fell}`;
}

export function hitRateText(rate: Pick<HitRate, "verified" | "judged">): string {
  return rate.judged ? `${rate.verified} of ${rate.judged} verified` : "No 28-day grade yet";
}

export function hitRateNote(rate: Pick<HitRate, "unobservable" | "waiting">): string {
  const parts = [];
  if (rate.waiting) parts.push(`${rate.waiting} waiting for day 28`);
  if (rate.unobservable) parts.push(`${rate.unobservable} could not be observed`);
  return parts.join(", ");
}

/** What Simulate predicted for the metric an engine is graded on. */
export function predictionText(prediction: Prediction, metric: GradedMetric): string {
  const found = prediction[metric];
  if (found.verdict !== "supported") return `Simulate did not find ${METRIC_NAME[metric].toLowerCase()} supported`;
  const interval = found.low !== null && found.high !== null ? ` (95% interval ${signedPoints(found.low)} to ${signedPoints(found.high)})` : "";
  return `${signedPoints(found.difference)}${interval}`;
}

/** Whether the days before a date hold enough live answers to grade a change against. */
export function coverageText(coverage: Coverage, beforeDays: number): string {
  const seen = `${plural(coverage.runs, "answer")} on ${coverage.days} of the ${beforeDays} days before`;
  if (coverage.enough) return `${seen}: enough to grade against.`;
  if (!coverage.runs) return `No answers in the ${beforeDays} days before: a change dated here cannot be graded.`;
  if (coverage.questions_short) return `${seen}, and ${plural(coverage.questions_short, "question")} with too few: a change dated here cannot be graded.`;
  return `${seen}: too few days to grade against.`;
}

export const liveRuns = (count: number) => `${count} live run${count === 1 ? "" : "s"} a day`;

/** What switching the schedule on spends: it asks every tracked question of the project, not only these. */
export function scheduleCost(schedule: Pick<Schedule, "runs_per_day" | "project_runs_per_day" | "daily_run_cap">): string {
  const all = Math.max(schedule.project_runs_per_day ?? 0, schedule.runs_per_day);
  if (all <= schedule.runs_per_day) return "";
  const capped = schedule.daily_run_cap < all ? `, cut to the daily limit of ${schedule.daily_run_cap}` : "";
  return ` The schedule asks every tracked question of the project, which comes to ${liveRuns(all)}${capped}; these questions are asked first.`;
}

/** The token rides in the part of the address after #, which browsers never send to a server. */
export function shareUrl(origin: string, token: string): string {
  return `${origin}/shared#${token}`;
}

export function tokenFromHash(hash: string): string {
  return hash.replace(/^#/, "").trim();
}
