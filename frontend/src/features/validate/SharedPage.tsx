import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { IntervalBar, scaleOf } from "@/features/experiments/IntervalBar";
import { FixtureBanner } from "@/features/shell/Shell";
import { percent, signedPoints, verdictLabel, verdictTone } from "@/features/experiments/types";
import { HitRates, OutcomesTable } from "@/features/validate/OutcomesTable";
import { dayText, tokenFromHash, type Shared, type SharedExperiment } from "@/features/validate/types";
import { Tooltip } from "@/components/Tooltip";
import { Badge } from "@/components/Badge";

class SharedError extends Error {
  readonly status: number;
  constructor(status: number) {
    super(String(status));
    this.status = status;
  }
}

/**
 * Reads with the token alone. It does not use the app's client: no cookie is sent, and a refusal
 * must show a message here, not send a reader who has no account to the sign-in page.
 */
async function open(token: string): Promise<Shared> {
  const response = await fetch("/api/v1/shared", {
    headers: { "X-Share-Token": token },
    credentials: "omit",
    cache: "no-store",
    referrerPolicy: "no-referrer",
  });
  if (!response.ok) throw new SharedError(response.status);
  return (await response.json()) as Shared;
}

const METRICS: { key: string; label: string }[] = [
  { key: "visibility_share", label: "Visibility share" },
  { key: "citation_rate", label: "Citation rate" },
  { key: "mention_rate", label: "Mention rate" },
];

export function SharedPage() {
  const [token] = useState(() => tokenFromHash(window.location.hash));
  const shared = useQuery({ queryKey: ["shared", token], queryFn: () => open(token), enabled: !!token, retry: false });

  // A shared page is for the person holding the link, not for search engines.
  useEffect(() => {
    const meta = document.createElement("meta");
    meta.name = "robots";
    meta.content = "noindex, nofollow";
    document.head.appendChild(meta);
    const referrer = document.createElement("meta");
    referrer.name = "referrer";
    referrer.content = "no-referrer";
    document.head.appendChild(referrer);
    const title = document.title;
    document.title = "Shared from GeoRilla";
    return () => {
      meta.remove();
      referrer.remove();
      document.title = title;
    };
  }, []);

  const status = shared.error instanceof SharedError ? shared.error.status : 0;
  const data = shared.data;
  return (
    <main className="shared-page">
      <div>
        <header className="flex flex-wrap items-end justify-between gap-2">
          <p className="text-sm font-medium">GeoRilla <span className="muted font-normal">· read-only</span></p>
          {data ? <p className="muted text-xs">As of {dayText(data.as_of)} · link expires {dayText(data.expires_at)}</p> : null}
        </header>
        <FixtureBanner show={!!data?.fixture} />
        {!token ? <Message title="This link is incomplete" text="Ask whoever sent it for the full link." /> : null}
        {token && shared.isPending ? <p className="muted text-sm" role="status">Loading…</p> : null}
        {status === 410 ? <Message title="This link has expired" text="Ask whoever sent it for a new one." /> : null}
        {status === 404 ? <Message title="This link is not available" text="It was revoked, or the address is not complete." /> : null}
        {shared.isError && status !== 410 && status !== 404 ? <Message title="Could not open this link" text="Try again in a moment." /> : null}
        {data?.kind === "experiment" ? <ExperimentView project={data.project} experiment={data.experiment} /> : null}
        {data?.kind === "outcomes" ? (
          <>
            <h1 className="page-title">{data.project}: outcomes</h1>
            <p className="muted max-w-[72ch] text-sm">
              Experiments whose simulated effect was supported, followed on real AI engines. 7, 14 and 28 days after
              the change shipped, the live answers of the week before are compared with the two weeks before the change.
            </p>
            {data.outcomes.experiments.length === 0 ? (
              <p className="muted text-sm">Nothing is being followed yet.</p>
            ) : (
              <>
                <HitRates rates={data.outcomes.hit_rate} />
                <section className="panel overflow-x-auto p-4" aria-label="Outcomes" tabIndex={0}>
                  <OutcomesTable data={data.outcomes} />
                  <p className="muted mt-3 text-xs">
                    A grade says the metric moved on that engine after the change, not that the change caused it. Days are counted in UTC.
                  </p>
                </section>
              </>
            )}
          </>
        ) : null}
      </div>
    </main>
  );
}

function Message({ title, text }: { title: string; text: string }) {
  return (
    <section className="panel grid gap-1 p-5" role="alert">
      <h1 className="text-base font-medium">{title}</h1>
      <p className="muted text-sm">{text}</p>
    </section>
  );
}

function ExperimentView({ project, experiment }: { project: string; experiment: SharedExperiment }) {
  const judged = experiment.judged_on ?? "visibility_share";
  const judgedLabel = METRICS.find((row) => row.key === judged)?.label ?? "Visibility share";
  const primary = experiment.metrics[judged];
  const difference = (question: SharedExperiment["questions"][number]) => {
    if (judged === "visibility_share") return question.difference;
    const before = question.baseline[judged];
    const after = question.treatment[judged];
    return before === null || after === null ? null : after - before;
  };
  const finished = experiment.status === "finished";
  const scale = scaleOf({ metrics: experiment.metrics });
  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="muted text-sm">{project}</p>
          <h1 className="page-title mb-1">{experiment.name}</h1>
          {experiment.hypothesis ? <p className="max-w-[70ch] text-sm">{experiment.hypothesis}</p> : null}
          <p className="muted mt-1 text-sm">
            {experiment.questions.length} question{experiment.questions.length === 1 ? "" : "s"} · {experiment.n} run{experiment.n === 1 ? "" : "s"} per side
            {experiment.finished_at ? ` · finished ${dayText(experiment.finished_at)}` : ""}
          </p>
        </div>
        <Tooltip content="Measured in GeoRilla's simulated engine, not on a live AI engine"><Badge kind="simulated">Simulated</Badge></Tooltip>
      </div>
      {primary ? (
        <dl className="verdicts" aria-label="Result">
          <div className={`verdict ${verdictTone(finished ? experiment.verdict : null)}`}>
            <dt>Verdict</dt>
            <dd className="font-medium">{finished ? verdictLabel(experiment.verdict, primary.reason) : "Not finished"}</dd>
            <dd className="muted">On {judgedLabel.toLowerCase()}, the primary metric</dd>
          </div>
          <div className="verdict verdict-flat">
            <dt>Effect</dt>
            <dd className="font-medium">{signedPoints(primary.difference)}</dd>
            <dd className="muted">
              {primary.low !== null && primary.high !== null ? `95% interval ${signedPoints(primary.low)} to ${signedPoints(primary.high)}` : "No interval"}
            </dd>
          </div>
        </dl>
      ) : (
        <p className="muted text-sm">This experiment has no result yet.</p>
      )}
      {primary ? (
        <section aria-label="Metrics" className="panel overflow-x-auto p-4" tabIndex={0}>
          <table className="result-table" data-num="2 3 4">
            <thead>
              <tr>
                <th scope="col">Metric</th><th scope="col">Baseline</th><th scope="col">With the change</th>
                <th scope="col">Difference</th><th scope="col">95% interval</th>
              </tr>
            </thead>
            <tbody>
              {METRICS.filter((row) => experiment.metrics[row.key]).map((row) => {
                const value = experiment.metrics[row.key];
                return (
                  <tr key={row.key}>
                    <th scope="row" className="font-normal">{row.label}</th>
                    <td>{percent(value.baseline, 1)}</td>
                    <td>{percent(value.treatment, 1)}</td>
                    <td>{signedPoints(value.difference)}</td>
                    <td className="min-w-[220px]"><IntervalBar value={value} scale={scale} /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </section>
      ) : null}
      {experiment.questions.length ? (
        <section aria-label="By question" className="panel overflow-x-auto p-4" tabIndex={0}>
          <table className="result-table" data-num="2 3 4">
            <thead>
              <tr><th scope="col">Question</th><th scope="col">Baseline</th><th scope="col">With the change</th><th scope="col">Difference</th></tr>
            </thead>
            <tbody>
              {experiment.questions.map((question, index) => (
                <tr key={index}>
                  <th scope="row" className="min-w-[260px] font-normal">{question.text}</th>
                  <td>{percent(question.baseline[judged], 1)}</td>
                  <td>{percent(question.treatment[judged], 1)}</td>
                  <td>{signedPoints(difference(question))}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="muted mt-3 text-xs">{judgedLabel} per question, in a simulated engine. It is a prediction, not a measurement on a live AI engine.</p>
        </section>
      ) : null}
    </>
  );
}
