import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router";
import { api } from "@/api/client";
import { STATUS_WORD, verdictLabel, verdictTone, type Experiment } from "@/features/experiments/types";
import { PageHeading } from "@/components/sections";
import { buttonVariants } from "@/components/Button";
import { Badge, EXPERIMENT_STATUS_TONE } from "@/components/Badge";

export function ExperimentsPage() {
  const { projectId = "" } = useParams();
  const experiments = useQuery({
    queryKey: ["experiments", projectId],
    queryFn: () => api<{ experiments: Experiment[] }>(`/api/v1/projects/${projectId}/experiments`),
    refetchInterval: (query) =>
      (query.state.data?.experiments ?? []).some((row) => row.status === "running") ? 3000 : false,
  });
  const rows = experiments.data?.experiments ?? [];

  return (
    <div className="page">
      <div className="page-wide">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <PageHeading section="experiments">Experiments</PageHeading>
          <Link className={buttonVariants({ variant: "default" })} to={`/projects/${projectId}/experiments/new`}>New experiment</Link>
        </div>
        <p className="muted text-sm">
          An experiment asks the same questions in a baseline world and a treatment world, several times each,
          and reports whether the change moved your share of the answer.
        </p>
        {experiments.isPending ? <p className="muted text-sm">Loading…</p> : null}
        {experiments.isSuccess && rows.length === 0 ? (
          <p className="panel p-6 text-sm">
            No experiments yet. Add <Link className="link" to={`/projects/${projectId}/questions`}>questions</Link>,
            set up a treatment <Link className="link" to={`/projects/${projectId}/worlds`}>world</Link>, then start one.
          </p>
        ) : null}
        <ul className="grid gap-2" aria-label="Experiments">
          {rows.map((row) => (
            <li key={row.id}>
              <Link
                className="panel flex flex-wrap items-center gap-3 p-4 hover:bg-[var(--hover)]"
                to={`/projects/${projectId}/experiments/${row.id}`}
              >
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium">{row.name}</span>
                  <span className="muted block truncate text-sm">
                    {row.question_ids.length} question{row.question_ids.length === 1 ? "" : "s"} · {row.n} run
                    {row.n === 1 ? "" : "s"} per world · {row.model}
                  </span>
                </span>
                {row.status === "running" ? (
                  <span className="muted text-sm">
                    {row.progress.total - row.progress.active} of {row.progress.total} runs
                  </span>
                ) : null}
                {row.status === "finished" ? (
                  <span className={`verdict-pill ${verdictTone(row.verdict)}`}>{verdictLabel(row.verdict)}</span>
                ) : null}
                <Badge tone={EXPERIMENT_STATUS_TONE[row.status]}>{STATUS_WORD[row.status]}</Badge>
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
