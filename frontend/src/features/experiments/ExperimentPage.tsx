import { Play, Square, Trash2 } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { api, ApiError } from "@/api/client";
import {
  percent,
  signedPoints,
  STATUS_WORD,
  verdictLabel,
  verdictTone,
  METRIC_LABEL,
  type Experiment,
  type ExperimentResult,
  type Metric,
  type QuestionResult,
  type World,
} from "@/features/experiments/types";
import type { ExperimentCalibration } from "@/features/observe/types";
import { IntervalBar, scaleOf } from "@/features/experiments/IntervalBar";
import { WorldDiff } from "@/features/experiments/WorldDiff";
import { ShareButton } from "@/features/validate/ShareLinks";
import { Button, buttonVariants } from "@/components/Button";
import { Badge, EXPERIMENT_STATUS_TONE } from "@/components/Badge";
import { InfoTip, Tooltip } from "@/components/Tooltip";
import { AnswerLink, AnswerPanel, type AnswerRef } from "@/features/conversation/AnswerPanel";
import { useSort } from "@/lib/useSort";
import { ModalLink } from "@/components/ModalLink";
import { RECORD_PARAM, RecordChangeDialog } from "@/features/validate/ShippedChange";

const METRICS: Metric[] = ["visibility_share", "citation_rate", "mention_rate"];

export function ExperimentPage() {
  const { projectId = "", experimentId = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [error, setError] = useState("");

  const experiment = useQuery({
    queryKey: ["experiment", experimentId],
    queryFn: () => api<Experiment>(`/api/v1/experiments/${experimentId}`),
    refetchInterval: (query) => (query.state.data?.status === "running" ? 2000 : false),
  });
  const worlds = useQuery({
    queryKey: ["worlds", projectId],
    queryFn: () => api<{ worlds: World[] }>(`/api/v1/projects/${projectId}/worlds`),
  });

  const refresh = () => {
    setError("");
    void queryClient.invalidateQueries({ queryKey: ["experiment", experimentId] });
    void queryClient.invalidateQueries({ queryKey: ["experiments", projectId] });
  };
  const fail = (fallback: string) => (err: unknown) => setError(err instanceof ApiError ? err.message : fallback);

  const start = useMutation({
    mutationFn: () => api(`/api/v1/experiments/${experimentId}/start`, { method: "POST" }),
    onSuccess: refresh,
    onError: fail("Could not start the experiment"),
  });
  const stop = useMutation({
    mutationFn: () =>
      api(`/api/v1/experiments/${experimentId}/stop`, { method: "POST", body: JSON.stringify({ reason: "" }) }),
    onSuccess: refresh,
    onError: fail("Could not stop the experiment"),
  });
  const remove = useMutation({
    mutationFn: () => api(`/api/v1/experiments/${experimentId}`, { method: "DELETE" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["experiments", projectId] });
      navigate(`/projects/${projectId}/experiments`);
    },
    onError: fail("Could not delete the draft"),
  });

  const row = experiment.data;
  if (experiment.isPending) return <div className="page"><p className="muted text-sm">Loading…</p></div>;
  if (!row) return <div className="page"><p role="alert" className="danger text-sm">This experiment could not be loaded.</p></div>;

  const worldName = (id: string) => (worlds.data?.worlds ?? []).find((w) => w.id === id)?.name ?? "another change";
  // Until the list has loaded, assume the usual case: the baseline is the web as it is.
  const isDefault = (id: string) => (worlds.data?.worlds ?? []).find((w) => w.id === id)?.is_default ?? true;
  const result = row.result;
  const settled = row.progress.total - row.progress.active;
  const runCount = row.question_ids.length * 2 * row.n;
  // Followed on real engines when the simulated effect on visibility share or citation rate is supported.
  const tracked =
    row.status === "finished" &&
    (result?.metrics.visibility_share?.verdict === "supported" || result?.metrics.citation_rate?.verdict === "supported");
  // A mention on someone else's page is judged on being named, which is not followed on real engines yet.
  const mentionSupported = row.status === "finished" && !tracked && row.judged_on === "mention_rate" && row.verdict === "supported";
  const bothSides = row.pages_on_both_sides ?? 0;

  return (
    <div className="page">
      <RecordChangeDialog projectId={projectId} />
      <div className="page-wide">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-sm">
              <Link className="link" to={`/projects/${projectId}/experiments`}>Experiments</Link>
            </p>
            <h1 className="page-title mb-1">{row.name}</h1>
            {row.hypothesis ? <p className="max-w-[70ch] text-sm">{row.hypothesis}</p> : null}
            <p className="muted mt-1 text-sm">
              {row.question_ids.length} question{row.question_ids.length === 1 ? "" : "s"} · {row.n} run
              {row.n === 1 ? "" : "s"} per side · {row.model}
              {row.effort !== "default" ? ` · ${row.effort}` : ""} ·{" "}
              {row.baseline_world_id === row.treatment_world_id ? (
                "no change: both sides are the web as it is"
              ) : (
                <>
                  <Link className="link" to={`/projects/${projectId}/changes/${row.treatment_world_id}`}>the change</Link>
                  {" against "}
                  {isDefault(row.baseline_world_id) ? "the web as it is" : (
                    <Link className="link" to={`/projects/${projectId}/changes/${row.baseline_world_id}`}>{worldName(row.baseline_world_id)}</Link>
                  )}
                </>
              )}
            </p>
            {bothSides ? (
              <p className="muted mt-1 flex items-center gap-1.5 text-sm">
                Both sides are shown {bothSides === 1 ? "the page" : `the ${bothSides} pages`} under test: as {bothSides === 1 ? "it reads" : "they read"} today on one side, with the change on the other.
                <InfoTip label="About pages shown on both sides">
                  <p>Real engines find {bothSides === 1 ? "this page" : "these pages"}, and the test's own search may not.</p>
                  <p>Showing {bothSides === 1 ? "it" : "them"} on both sides means the result measures the new wording, not being found.</p>
                </InfoTip>
              </p>
            ) : null}
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <Tooltip content="Measured in GeoRilla's simulated engine, not on a live AI engine"><Badge kind="simulated">Simulated</Badge></Tooltip>
            <Badge tone={EXPERIMENT_STATUS_TONE[row.status]}>{STATUS_WORD[row.status]}</Badge>
          </div>
        </div>

        {error ? <p role="alert" className="danger text-sm">{error}</p> : null}

        {row.status === "draft" ? (
          <section className="panel grid gap-3 p-5" aria-label="Start">
            <p className="text-sm">
              Starting makes <strong>{runCount}</strong> runs.
            </p>
            <WorldDiff baselineId={row.baseline_world_id} treatmentId={row.treatment_world_id} />
            {row.baseline_world_id !== row.treatment_world_id ? (
              <p className="text-sm">
                <Link className="link" to={`/projects/${projectId}/changes/${row.treatment_world_id}`}>Edit the change</Link>
              </p>
            ) : null}
            <div className="flex gap-2">
              <Tooltip content="Each run calls the model and may search the web. The change is recorded at that moment: later edits to it do not affect this experiment.">
                <Button type="button" variant="default" disabled={start.isPending} onClick={() => start.mutate()}><Play aria-hidden />Start experiment</Button>
              </Tooltip>
              <Button type="button" variant="destructive" disabled={remove.isPending} onClick={() => remove.mutate()}><Trash2 aria-hidden />Delete draft</Button>
            </div>
          </section>
        ) : null}

        {row.status === "running" ? (
          <section className="panel grid gap-3 p-5" aria-label="Progress">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-sm" role="status">{settled} of {row.progress.total} runs done</p>
              <Button type="button" variant="outline" disabled={stop.isPending} onClick={() => stop.mutate()}><Square aria-hidden />Stop</Button>
            </div>
            <progress className="w-full" max={row.progress.total} value={settled} aria-label="Runs done" />
            <p className="muted text-sm">
              You can leave this page. Intervals and the verdict appear once every run has finished.
            </p>
          </section>
        ) : null}

        {row.status === "stopped" ? (
          <p className="notice text-sm">Stopped{row.stop_reason ? `: ${row.stop_reason}` : ""}. Results below cover the runs that finished.</p>
        ) : null}

        {tracked ? (
          <section className="panel flex flex-wrap items-center justify-between gap-3 p-5" aria-label="Next step">
            <p className="max-w-[64ch] text-sm">
              The effect is supported in the simulated engine. Ship the change on your site, record it, and GeoRilla
              checks 7, 14 and 28 days later whether the real engines moved.
            </p>
            <ModalLink name={RECORD_PARAM} value={row.id} className={buttonVariants({ variant: "default" })}>Record shipped change</ModalLink>
          </section>
        ) : null}

        {mentionSupported ? (
          <section className="panel p-5" aria-label="Next step">
            <p className="max-w-[64ch] text-sm">
              The effect is supported in the simulated engine. The next step is yours: ask the site for the mention, or post it.
              GeoRilla does not follow a mention on real engines yet, so there is nothing to record here.
            </p>
          </section>
        ) : null}

        {result && row.status !== "draft" ? <Result experiment={row} result={result} projectId={projectId} /> : null}

        {row.status === "finished" ? (
          <section className="panel grid gap-3 p-5" aria-label="Share">
            <h2 className="text-sm font-medium">Share this result</h2>
            <ShareButton projectId={projectId} kind="experiment" experimentId={row.id} label="Make a read-only link" />
          </section>
        ) : null}
      </div>
    </div>
  );
}

/** How far the simulated baseline cites the same domains as real engines, for the questions observed. */
function CalibrationTile({ experimentId, projectId, finished }: { experimentId: string; projectId: string; finished: boolean }) {
  const calibration = useQuery({
    queryKey: ["experiment-calibration", experimentId, finished],
    queryFn: () => api<ExperimentCalibration>(`/api/v1/experiments/${experimentId}/calibration`),
  });
  const data = calibration.data;
  const total = data?.questions.length ?? 0;
  const observed = data?.questions.filter((question) => question.live_runs > 0).length ?? 0;
  const silent = data?.questions.filter((question) => question.missing === "engine_cited_nothing").length ?? 0;
  return (
    <div className="verdict verdict-flat">
      <dt>Match with real engines</dt>
      <dd className="font-medium">
        {!data ? "…" : data.overlap === null ? "Not measured" : `${percent(data.overlap)} of cited domains shared`}
      </dd>
      <dd className="muted">
        {!data
          ? "Comparing with observations"
          : data.overlap !== null
            ? `Simulated baseline against live answers, on ${data.measured_questions} of ${total} questions. The baseline cited ${percent(data.live_also_simulated)} of the domains the real engines cited`
            : observed === 0
              ? <>None of these questions has been observed. <Link className="link" to={`/projects/${projectId}/questions`}>Observe them</Link></>
              : silent
                ? "The real engines cited no source for these questions, so there is nothing to compare"
                : "Appears once baseline runs have finished"}
      </dd>
    </div>
  );
}

function Result({ experiment, result, projectId }: { experiment: Experiment; result: ExperimentResult; projectId: string }) {
  const judged: Metric = experiment.judged_on ?? "visibility_share";
  const primary = result.metrics[judged];
  const byQuestion = useSort<"baseline" | "treatment" | "difference">();
  const questionRows = byQuestion.apply(result.questions, (question, key) =>
    key === "difference" ? questionDifference(question, judged) : question[key][judged],
  );
  const finished = experiment.status === "finished";
  const verdict = finished ? experiment.verdict : null;
  const checks = result.checks;
  const allFired = checks.treatment_runs > 0 && checks.treatment_runs_with_rule === checks.treatment_runs;
  const sameWorld = experiment.baseline_world_id === experiment.treatment_world_id;

  return (
    <>
      <dl className="verdicts" aria-label="Result">
        <div className={`verdict ${verdictTone(verdict)}`}>
          <dt>Verdict</dt>
          <dd className="font-medium">{finished ? verdictLabel(verdict, primary.reason) : "Not finished"}</dd>
          <dd className="muted">
            On {METRIC_LABEL[judged].toLowerCase()}, the primary metric
            {judged === "mention_rate" ? ": the change touches only other sites' pages, which cannot make an engine cite yours" : ""}
          </dd>
        </div>
        <div className="verdict verdict-flat">
          <dt>Effect</dt>
          <dd className="font-medium">{signedPoints(primary.difference)}</dd>
          <dd className="muted">
            {primary.low !== null && primary.high !== null
              ? `95% interval ${signedPoints(primary.low)} to ${signedPoints(primary.high)}`
              : "Interval appears when every run has finished"}
          </dd>
        </div>
        <CalibrationTile experimentId={experiment.id} projectId={projectId} finished={finished} />
      </dl>

      <section aria-label="Checks" className="panel p-4 text-sm">
        <h2 className="mb-2 text-sm font-medium">Checks</h2>
        <ul className="grid gap-1">
          <li>
            {result.runs.completed} of {result.runs.expected} runs completed
            {result.runs.not_completed ? `; ${result.runs.not_completed} failed, were cancelled or were interrupted` : ""}.
          </li>
          <li>Both sides read the same search results for {checks.pinned_queries} quer{checks.pinned_queries === 1 ? "y" : "ies"}.</li>
          {!sameWorld ? (
            <li className={allFired ? undefined : "check-warn"}>
              The change took effect in {checks.treatment_runs_with_rule} of {checks.treatment_runs} treatment runs
              {allFired ? "." : ". Where none fired, the web looked the same as without the change."}
            </li>
          ) : null}
          {checks.effort_ignored_runs ? (
            <li className="check-warn">
              The model does not accept effort "{experiment.effort}", so {checks.effort_ignored_runs} run
              {checks.effort_ignored_runs === 1 ? "" : "s"} used its default effort.
            </li>
          ) : null}
          {checks.failed_steps ? <li className="check-warn">{checks.failed_steps} search or page step{checks.failed_steps === 1 ? "" : "s"} failed during the runs.</li> : null}
        </ul>
      </section>

      <section aria-label="Metrics" className="panel overflow-x-auto p-4" tabIndex={0}>
        <table className="result-table" data-num="2 3 4">
          <thead>
            <tr>
              <th scope="col">Metric</th>
              <th scope="col">Baseline</th>
              <th scope="col">Treatment</th>
              <th scope="col"><span className="inline-flex items-center gap-1">Difference<InfoTip label="About the difference"><p>The mean over questions of treatment minus baseline.</p></InfoTip></span></th>
              <th scope="col"><span className="inline-flex items-center gap-1">95% interval around zero<InfoTip label="About the interval"><p>Green lies above zero, red below, grey crosses zero.</p></InfoTip></span></th>
            </tr>
          </thead>
          <tbody>
            {[judged, ...METRICS.filter((key) => key !== judged)].map((key) => {
              const value = result.metrics[key];
              return (
                <tr key={key}>
                  <th scope="row" className={key === judged ? "font-medium" : "font-normal"}>
                    {METRIC_LABEL[key]}{key === judged ? " (primary)" : ""}
                  </th>
                  <td>{percent(value.baseline, 1)}</td>
                  <td>{percent(value.treatment, 1)}</td>
                  <td>{signedPoints(value.difference)}</td>
                  <td><IntervalBar value={value} scale={scaleOf(result)} /></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>

      <section aria-label="By question" className="panel overflow-x-auto p-4" tabIndex={0}>
        <h2 className="mb-2 text-sm font-medium">By question{judged === "visibility_share" ? "" : `: ${METRIC_LABEL[judged].toLowerCase()}`}</h2>
        <table className="result-table" data-num="2 3 4">
          <thead>
            <tr>
              <th scope="col">Question</th>
              {(["baseline", "treatment", "difference"] as const).map((key) => (
                <th key={key} scope="col" aria-sort={byQuestion.aria(key)}>
                  <button type="button" className="sort-btn" onClick={() => byQuestion.by(key)}>{key[0].toUpperCase() + key.slice(1)}</button>
                </th>
              ))}
              <th scope="col">Answers</th>
            </tr>
          </thead>
          <tbody>
            {questionRows.map((question) => (
              <QuestionRow key={question.question_id} question={question} metric={judged} />
            ))}
          </tbody>
        </table>
      </section>
      <AnswerPanel projectId={projectId} answers={answerList(questionRows)} />

      <p className="muted text-xs">
        {result.tokens.prompt.toLocaleString()} prompt and {result.tokens.completion.toLocaleString()} completion tokens
        {result.cost !== null ? ` · cost ${result.cost.toFixed(4)}` : " · no price is configured for this model"}.
      </p>
    </>
  );
}

/** Every answer in the table, question by question in the order shown, baseline before treatment: the panel's order. */
function answerList(questions: QuestionResult[]): AnswerRef[] {
  return questions.flatMap((question) =>
    (["baseline", "treatment"] as const).flatMap((side) => {
      const ids = question[side].conversation_ids;
      const word = side === "baseline" ? "Baseline" : "Treatment";
      return ids.map((id, index) => ({ id, label: `${word} answer ${index + 1}` }));
    }),
  );
}

/** Treatment minus baseline for one question, on the figure the experiment is judged on. */
function questionDifference(question: QuestionResult, metric: Metric): number | null {
  if (metric === "visibility_share") return question.difference;
  const before = question.baseline[metric];
  const after = question.treatment[metric];
  return before === null || after === null ? null : after - before;
}

function QuestionRow({ question, metric }: { question: QuestionResult; metric: Metric }) {
  const links = (ids: string[], label: string) =>
    ids.map((id, index) => (
      <AnswerLink key={id} id={id} className="answer-chip" aria-label={`${label} answer ${index + 1}`}>
        {index + 1}
      </AnswerLink>
    ));
  return (
    <tr>
      <th scope="row" className="max-w-[36ch] font-normal">{question.text}</th>
      <td>{percent(question.baseline[metric], 1)} <span className="muted">({question.baseline.runs})</span></td>
      <td>{percent(question.treatment[metric], 1)} <span className="muted">({question.treatment.runs})</span></td>
      <td>{signedPoints(questionDifference(question, metric))}</td>
      <td>
        <span className="grid gap-1.5 text-xs">
          <span className="flex items-center gap-2"><span className="muted w-[4.5rem]">Baseline</span><span className="answer-chips">{links(question.baseline.conversation_ids, "Baseline")}</span></span>
          <span className="flex items-center gap-2"><span className="muted w-[4.5rem]">Treatment</span><span className="answer-chips">{links(question.treatment.conversation_ids, "Treatment")}</span></span>
        </span>
      </td>
    </tr>
  );
}
