import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import { api, ApiError } from "@/api/client";

export type ReviewMatch = { term: string; layer: string; excerpt: string; evidence_ref: string; start?: number | null; end?: number | null };
export type ProposedFinding = { id: string; statement: string; status: string; confidence?: string | null };
export type NextExperiment = { index: number; title: string; rationale: string; single_variable_to_change: string };
export type Review = {
  status: string;
  summary: string;
  objective_result?: string;
  objective_label: string;
  exposure_label: string;
  attribution_label: string;
  attribution_status: string;
  term_observed_before_treatment: boolean | "unknown";
  checks: {
    objective: { type?: string | null; label?: string; limitation: string | null; matches: ReviewMatch[] };
    temporal?: {
      earliest?: ReviewMatch | null;
      first_treatment?: { evidence_ref: string; changed_delivered?: boolean } | null;
      layers?: Record<string, ReviewMatch[]>;
    };
    attribution: { notice: string };
  };
  analyst: null | {
    summary?: string;
    next_experiments?: NextExperiment[];
    proposed_findings?: ProposedFinding[];
    takeaways?: { text: string; fact_refs: string[] }[];
  };
  analyst_error?: string | null;
};

const LAYER_LABEL: Record<string, string> = {
  user_context: "Earlier in the conversation",
  search_query: "In a search query",
  source: "In a delivered source",
  answer: "In the answer",
};

const OBJECTIVE_TYPE: Record<string, string> = {
  term_mention: "Term mention",
  followup_search: "Follow-up search",
  custom_rubric: "Custom rubric",
};

function objectiveTone(result: string | undefined): string {
  if (result === "met") return "verdict-good";
  if (result === "not_met") return "verdict-bad";
  return "verdict-flat";
}

function exposureTone(observed: boolean | "unknown"): string {
  if (observed === true) return "verdict-warn";
  if (observed === false) return "verdict-good";
  return "verdict-flat";
}

function attributionTone(status: string): string {
  if (status === "supported_within_experiment") return "verdict-good";
  if (status === "inconclusive") return "verdict-warn";
  return "verdict-flat";
}

export function ReviewCard({
  review,
  analystConfigured,
  projectId,
  runId,
}: {
  review: Review;
  analystConfigured: boolean;
  projectId?: string;
  runId?: string;
}) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const prepare = useMutation({
    mutationFn: (index: number) => api<{ experiment_id: string; single_variable_to_change?: string }>(
      `/api/v1/runs/${runId}/experiment-drafts`,
      { method: "POST", body: JSON.stringify({ index }) },
    ),
    onSuccess: (draft) => {
      navigate(`/projects/${projectId}/experiments?draft=${draft.experiment_id}`, { state: { draft } });
    },
  });
  const accept = useMutation({
    mutationFn: (findingId: string) => api(`/api/v1/findings/${findingId}`, {
      method: "PATCH",
      body: JSON.stringify({ status: "accepted" }),
    }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["review", runId] }),
  });

  const objective = review.checks.objective;
  const temporal = review.checks.temporal;
  const matches = objective.matches ?? [];
  const earliest = temporal?.earliest ?? null;
  const findings = review.analyst?.proposed_findings ?? [];
  const experiments = review.analyst?.next_experiments ?? [];
  const objectiveName = objective.label || (objective.type ? OBJECTIVE_TYPE[objective.type] ?? objective.type : "");

  return (
    <details className="rounded-lg border px-3 py-2" aria-label="Run review">
      <summary>{review.summary}</summary>
      <div className="mt-3 grid gap-4 text-sm">
        <dl className="verdicts" aria-label="Checks">
          <div className={`verdict ${objectiveTone(review.objective_result)}`}>
            <dt>Objective</dt>
            <dd className="font-medium">{review.objective_label}</dd>
            {objectiveName ? <dd className="muted">{objectiveName}</dd> : null}
            {objective.limitation ? <dd className="muted">{objective.limitation}</dd> : null}
          </div>
          <div className={`verdict ${exposureTone(review.term_observed_before_treatment)}`}>
            <dt>Exposure</dt>
            <dd className="font-medium">{review.exposure_label}</dd>
            {earliest ? (
              <dd className="muted">First seen {LAYER_LABEL[earliest.layer]?.toLowerCase() ?? earliest.layer}: “{earliest.term}”</dd>
            ) : null}
            {temporal?.first_treatment ? (
              <dd className="muted">{temporal.first_treatment.changed_delivered ? "A treatment changed what the model saw." : "A treatment was configured but did not change what the model saw."}</dd>
            ) : null}
          </div>
          <div className={`verdict ${attributionTone(review.attribution_status)}`}>
            <dt>Attribution</dt>
            <dd className="font-medium">{review.attribution_label}</dd>
            {review.checks.attribution.notice ? <dd className="muted">{review.checks.attribution.notice}</dd> : null}
          </div>
        </dl>

        {matches.length ? (
          <section aria-label="Objective matches" className="grid gap-1">
            <h3 className="text-xs font-medium text-[var(--muted)]">Matches in the answer ({matches.length})</h3>
            <ul className="grid gap-1">
              {matches.map((match) => (
                <li key={`${match.evidence_ref}-${match.start ?? match.excerpt}`} className="flex gap-2">
                  <code className="ref-chip shrink-0">{match.term}</code>
                  <span className="min-w-0 text-[var(--muted)]"><Excerpt text={match.excerpt} term={match.term} /></span>
                </li>
              ))}
            </ul>
          </section>
        ) : null}

        <section aria-label="Analyst" className="grid gap-2">
          <h3 className="text-xs font-medium text-[var(--muted)]">Analyst</h3>
          {review.analyst_error ? <p>Analyst review failed. Deterministic checks are unchanged.</p> : null}
          {review.analyst?.summary ? <p>{review.analyst.summary}</p> : null}
          {!review.analyst_error && !review.analyst?.summary ? (
            <p className="muted">{analystConfigured ? "Analyst has not reviewed this run." : "Analyst is off."}</p>
          ) : null}
          {findings.length ? (
            <ul className="grid gap-2" aria-label="Proposed findings">
              {findings.map((finding) => (
                <li key={finding.id} className="chip grid gap-2">
                  <div className="flex items-start justify-between gap-3">
                    <p>{finding.statement}</p>
                    <span className={`finding-status finding-status-${finding.status}`}>{finding.status}</span>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {finding.status === "proposed" ? (
                      <button type="button" className="btn w-fit" disabled={accept.isPending} onClick={() => accept.mutate(finding.id)}>Accept</button>
                    ) : null}
                    {projectId ? <Link className="link text-xs" to={`/projects/${projectId}/notebook`}>Review in Notebook</Link> : null}
                  </div>
                </li>
              ))}
            </ul>
          ) : null}
          {experiments.length ? (
            <ul className="grid gap-2" aria-label="Suggested experiments">
              {experiments.map((item) => (
                <li key={item.index} className="chip grid gap-1">
                  <p className="font-medium">{item.title}</p>
                  <p>{item.rationale}</p>
                  <p className="muted">Change one variable: <span className="font-medium text-[var(--foreground)]">{item.single_variable_to_change}</span></p>
                  <button
                    type="button"
                    className="btn mt-1 w-fit"
                    disabled={!projectId || !runId || prepare.isPending}
                    onClick={() => prepare.mutate(item.index)}
                  >
                    Prepare experiment
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
          {prepare.error ? <p role="alert" className="danger">{prepare.error instanceof ApiError ? prepare.error.message : "Could not prepare the draft"}</p> : null}
        </section>
      </div>
    </details>
  );
}

function Excerpt({ text, term }: { text: string; term: string }) {
  const at = term ? text.toLowerCase().indexOf(term.toLowerCase()) : -1;
  if (at < 0) return <>{text}</>;
  return (
    <>
      {text.slice(0, at)}
      <mark className="hit">{text.slice(at, at + term.length)}</mark>
      {text.slice(at + term.length)}
    </>
  );
}
