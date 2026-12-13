import { Pencil } from "lucide-react";
import { momentText } from "@/lib/dates";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router";
import { api, ApiError } from "@/api/client";
import { percent, signedPoints } from "@/features/experiments/types";
import { ScheduleNotice } from "@/features/validate/OutcomesPage";
import { GradeCell } from "@/features/validate/OutcomesTable";
import { TrendChart } from "@/features/validate/TrendChart";
import { ChangeFields } from "@/features/validate/ShippedChange";
import { SettingsDialog } from "@/features/projects/SettingsDialog";
import {
  coverageText,
  dayText,
  GRADE_LABEL,
  METRIC_NAME,
  predictionText,
  type Cell,
  type OutcomeDetail,
} from "@/features/validate/types";
import { Button } from "@/components/Button";
import { InfoTip, Tooltip } from "@/components/Tooltip";
import { Badge } from "@/components/Badge";


export function OutcomePage() {
  const { projectId = "", experimentId = "" } = useParams();
  const queryClient = useQueryClient();
  const outcome = useQuery({
    queryKey: ["outcome", experimentId],
    queryFn: () => api<OutcomeDetail>(`/api/v1/experiments/${experimentId}/outcome`),
    retry: false,
  });
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["outcome", experimentId] });
    void queryClient.invalidateQueries({ queryKey: ["outcomes", projectId] });
    void queryClient.invalidateQueries({ queryKey: ["home", projectId] });
  };
  const grade = useMutation({
    mutationFn: () => api(`/api/v1/projects/${projectId}/outcomes/grade`, { method: "POST" }),
    onSuccess: refresh,
  });
  const gradedFor = useRef("");
  useEffect(() => {
    const key = `${experimentId}:${outcome.data?.track ?? ""}`;
    if ((outcome.data?.due ?? 0) > 0 && gradedFor.current !== key && !grade.isPending) {
      gradedFor.current = key;
      grade.mutate();
    }
  }, [outcome.data?.due, outcome.data?.track, experimentId, grade]);

  const data = outcome.data;
  const base = `/projects/${projectId}`;
  if (outcome.isError) {
    const unsupported = outcome.error instanceof ApiError && outcome.error.code === "experiment_not_supported";
    return (
      <div className="page">
        <div className="page-wide">
          <p className="text-sm"><Link className="link" to={`${base}/outcomes`}>Outcomes</Link></p>
          <p role="alert" className="notice text-sm">
            {unsupported
              ? "Only an experiment Simulate found supported is followed on the real engines."
              : outcome.error instanceof ApiError ? outcome.error.message : "Could not load this outcome."}
          </p>
        </div>
      </div>
    );
  }
  if (!data) return <div className="page"><div className="page-wide"><p className="muted text-sm">Loading…</p></div></div>;

  const change = data.shipped_change;
  return (
    <div className="page">
      <SettingsDialog projectId={projectId} />
      <div className="page-wide">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-sm"><Link className="link" to={`${base}/outcomes`}>Outcomes</Link></p>
            <h1 className="page-title mb-1">{data.experiment.name}</h1>
            {data.experiment.hypothesis ? <p className="max-w-[70ch] text-sm">{data.experiment.hypothesis}</p> : null}
            <p className="muted mt-1 text-sm">
              {data.experiment.questions.length} question{data.experiment.questions.length === 1 ? "" : "s"} ·{" "}
              <Link className="link" to={`${base}/experiments/${data.experiment.id}`}>Simulated result</Link>
            </p>
          </div>
          <span className="flex shrink-0 items-center gap-2">
            <Tooltip content="Measured on real AI engines"><Badge tone="success">Live</Badge></Tooltip>
            <span className="muted text-sm" role="status">{grade.isPending ? "Grading…" : ""}</span>
          </span>
        </div>

        <dl className="verdicts" aria-label="Prediction and change">
          <div className="verdict verdict-flat">
            <dt>Simulated effect</dt>
            {data.supported_metrics.map((metric) => (
              <dd key={metric}><span className="font-medium">{METRIC_NAME[metric]}</span> {predictionText(data.prediction, metric)}</dd>
            ))}
          </div>
          <div className="verdict verdict-flat">
            <dt>Shipped change</dt>
            <dd className={change ? "verdict-url" : "font-medium"}>{change?.url ?? "Not recorded"}</dd>
            <dd className="muted">
              {change ? `Applied ${dayText(change.applied_on)}` : "Until one is recorded, a rise cannot be tied to a change."}
            </dd>
          </div>
          <div className="verdict verdict-flat">
            <dt>Counted from</dt>
            <dd className="font-medium">{dayText(data.reference_date)}</dd>
            <dd className="muted">{change ? "The day the change was applied" : "The day the experiment finished"}</dd>
          </div>
        </dl>

        <ScheduleNotice schedule={data.schedule} questions={data.experiment.questions.length} />
        <ChangeForm data={data} onDone={refresh} />

        {data.targets.length === 0 ? (
          <section className="panel p-5" aria-label="Live results">
            <p className="muted text-sm">
              No engine has answered these questions in this period, so there is nothing to grade yet.
            </p>
          </section>
        ) : null}
        {data.targets.map((target) => (
          <section key={target.key} className="panel grid grid-cols-1 gap-4 overflow-x-auto p-4" aria-label={`${target.engine} live results`} tabIndex={0}>
            <div>
              <h2 className="flex items-center gap-1.5 text-sm font-medium">
                {target.engine}
                <InfoTip label={`About the ${target.engine} grades`}>
                  <p>
                    {target.predicted
                      ? "Simulate found this metric supported, so these grades count toward the hit rate."
                      : "Simulate did not find this metric supported, so these grades do not count toward the hit rate."}
                  </p>
                </InfoTip>
              </h2>
              <p className="muted text-xs">
                Graded on {METRIC_NAME[target.metric].toLowerCase()}
                {target.predicted ? "" : ", not counted toward the hit rate"}.{" "}
                {coverageText(target.coverage, data.before_days)}
              </p>
            </div>
            <table className="result-table" data-num="3 4 5 6">
              <thead>
                <tr>
                  <th scope="col">Checkpoint</th>
                  <th scope="col">Grade</th>
                  <th scope="col"><span className="inline-flex items-center gap-1">Before<InfoTip label="About before"><p>The {data.before_days} days before {dayText(data.reference_date)}.</p></InfoTip></span></th>
                  <th scope="col"><span className="inline-flex items-center gap-1">After<InfoTip label="About after"><p>The {data.after_days} days before the checkpoint.</p></InfoTip></span></th>
                  <th scope="col">Live change</th>
                  <th scope="col">95% interval</th>
                  <th scope="col">Answers</th>
                </tr>
              </thead>
              <tbody>{target.checkpoints.map((cell) => <CheckpointRow key={cell.days} cell={cell} />)}</tbody>
            </table>
            <TrendChart
              points={target.trend.map((point) => ({ date: point.date, runs: point.runs, value: point[target.metric] }))}
              engine={target.engine}
              metric={METRIC_NAME[target.metric]}
              start={target.coverage.start}
              reference={data.reference_date}
              referenceLabel={change ? "Change applied" : "Experiment finished"}
              checkpoints={target.checkpoints.map((cell) => ({ days: cell.days, date: cell.due_on }))}
              predicted={target.predicted ? data.prediction[target.metric].difference : null}
            />
          </section>
        ))}

        <p className="muted max-w-[80ch] text-xs">
          A grade says the metric moved on that engine after the change, not that the change caused it: engines and the
          web change on their own.{" "}
          <InfoTip label="When a window is judged">
            <p>A window is judged only when every question has at least {data.min_runs} live answers in it, made on at least {data.min_days} days.</p>
            <p>Days are counted in UTC.</p>
          </InfoTip>
          {data.experiment.target_pages.length
            ? ` Live figures count only the pages the experiment tested: ${data.experiment.target_pages.join(", ")}.`
            : ""}
          {data.other_setting_runs
            ? ` ${data.other_setting_runs} live answer${data.other_setting_runs === 1 ? " was" : "s were"} collected under the other search setting and left out.`
            : ""}
        </p>

        {data.ledger.length > 0 || data.earlier_grades.length > 0 ? (
          <section className="panel grid grid-cols-1 gap-3 p-5" aria-label="History">
            <h2 className="flex items-center gap-1.5 text-sm font-medium">
              History
              <InfoTip label="About the history">
                <p>Records and grades are never edited or deleted. A correction is a new record, and the newest one is in force.</p>
              </InfoTip>
            </h2>
            {data.ledger.length > 0 ? (
              <ol className="grid gap-2 text-sm">
                {data.ledger.map((row, index) => (
                  <li key={row.id ?? index} className="border-b border-[var(--line)] pb-2 last:border-b-0 last:pb-0">
                    {row.kind === "withdrawn" ? "Withdrawn" : <>Shipped <span className="break-all">{row.url}</span>, applied {dayText(row.applied_on)}</>}
                    {index === 0 ? <Badge tone="success" className="ml-2">In force</Badge> : null}
                    <span className="muted block text-xs">
                      Recorded {row.created_at ? momentText(row.created_at) : ""}
                      {row.note ? ` · ${row.note}` : ""}
                    </span>
                  </li>
                ))}
              </ol>
            ) : null}
            {data.earlier_grades.length > 0 ? (
              <>
              <p id="earlier-grades-note" className="muted text-xs">Grades made against an earlier record. They no longer count.</p>
              <div className="table-scroll" role="region" aria-label="Earlier grades" tabIndex={0}>
              <table className="result-table" data-num="5" aria-describedby="earlier-grades-note">
                <thead>
                  <tr><th scope="col">Engine</th><th scope="col">Checkpoint</th><th scope="col">Counted from</th><th scope="col">Grade</th><th scope="col">Live change</th></tr>
                </thead>
                <tbody>
                  {data.earlier_grades.map((row, index) => (
                    <tr key={index}>
                      <th scope="row" className="font-normal">{row.engine}</th>
                      <td>Day {row.days}</td>
                      <td>{dayText(row.reference_date)}{row.attributed ? "" : ", no change on record"}</td>
                      <td>{GRADE_LABEL[row.grade]}</td>
                      <td>{row.grade === "unobservable" ? "–" : signedPoints(row.difference)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              </div>
              </>
            ) : null}
          </section>
        ) : null}
      </div>
    </div>
  );
}

function CheckpointRow({ cell }: { cell: Cell }) {
  const judged = cell.state === "graded" && cell.grade !== "unobservable";
  const graded = cell.state === "graded";
  return (
    <tr>
      <th scope="row" className="font-normal">Day {cell.days}<span className="muted block text-xs">{dayText(cell.due_on)}</span></th>
      <td><GradeCell cell={cell} /></td>
      <td>{graded ? percent(cell.before_rate, 1) : "–"}</td>
      <td>{graded ? percent(cell.after_rate, 1) : "–"}</td>
      <td>{judged ? signedPoints(cell.difference) : "–"}</td>
      <td>{judged && cell.low != null && cell.high != null ? `${signedPoints(cell.low)} to ${signedPoints(cell.high)}` : "–"}</td>
      <td>{graded ? `${cell.before_runs ?? 0} before, ${cell.after_runs ?? 0} after` : "–"}</td>
    </tr>
  );
}

/** Record the change that shipped, correct it, or withdraw it. Every one of these adds a record. */
function ChangeForm({ data, onDone }: { data: OutcomeDetail; onDone: () => void }) {
  const current = data.shipped_change;
  const [open, setOpen] = useState(!current);
  const [saved, setSaved] = useState("");

  return (
    <section className="panel grid gap-3 p-5" aria-label="Shipped change">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-1.5 text-sm font-medium">
          {current ? "Shipped change on record" : "Record the shipped change"}
          <InfoTip label="About recording the shipped change">
            <p>Say which page changed on your site and the day it went live. Checkpoints are then counted from that day, and a rise can be graded as verified.</p>
          </InfoTip>
        </h2>
        <span className="flex items-center gap-3">
          <span className="muted text-sm" role="status">{saved}</span>
          {current ? <Button type="button" variant="outline" aria-expanded={open} onClick={() => setOpen((value) => !value)}><Pencil aria-hidden />Correct or withdraw</Button> : null}
        </span>
      </div>
      {open ? (
        <ChangeFields
          data={data}
          onDone={(message) => {
            setSaved(message);
            setOpen(false);
            onDone();
          }}
        />
      ) : null}
    </section>
  );
}
