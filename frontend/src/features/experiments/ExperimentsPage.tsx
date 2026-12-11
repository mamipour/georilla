import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, FlaskConical, MessageSquare, Plus } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { api, ApiError } from "@/api/client";
import { changeLabel, describeCounts, liveChanges, useChanges, type Change } from "@/features/changes/changes";
import { momentText } from "@/lib/dates";
import { STATUS_WORD, verdictLabel, verdictTone, type Experiment } from "@/features/experiments/types";
import { PageHeading } from "@/components/sections";
import { Button, buttonVariants } from "@/components/Button";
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
          <Link className={buttonVariants({ variant: "default" })} to={`/projects/${projectId}/experiments/new`}><Plus aria-hidden />New experiment</Link>
        </div>
        <p className="muted text-sm">
          An experiment asks the same questions on the web as it is and on the web with one change of yours,
          several times each, and reports whether the change moved your share of the answer.
        </p>
        {experiments.isPending ? <p className="muted text-sm">Loading…</p> : null}
        {experiments.isSuccess && rows.length === 0 ? (
          <p className="panel p-6 text-sm">
            No experiments yet. Add <Link className="link" to={`/projects/${projectId}/questions`}>questions</Link>,
            then set up an experiment with the change you want to test.
          </p>
        ) : null}
        <ul className="grid gap-2" aria-label="Experiments">
          {rows.map((row) => (
            <li key={row.id} className="min-w-0">
              <Link
                className="panel flex flex-wrap items-center gap-3 p-4 hover:bg-[var(--hover)]"
                to={`/projects/${projectId}/experiments/${row.id}`}
              >
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium">{row.name}</span>
                  <span className="muted block truncate text-sm">
                    {row.baseline_world_id === row.treatment_world_id ? "No change: a noise check" : describeCounts(row.change)} ·{" "}
                    {row.question_ids.length} question{row.question_ids.length === 1 ? "" : "s"} · {row.n} run
                    {row.n === 1 ? "" : "s"} per side · {row.model}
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
        <UntestedChanges projectId={projectId} />
      </div>
    </div>
  );
}

/** Changes no experiment tests yet: drafted from a pathway, or made while exploring. */
function UntestedChanges({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const changes = useChanges(projectId);
  const [error, setError] = useState("");
  const archive = useMutation({
    mutationFn: (id: string) => api(`/api/v1/worlds/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      setError("");
      void queryClient.invalidateQueries({ queryKey: ["changes", projectId] });
      void queryClient.invalidateQueries({ queryKey: ["worlds", projectId] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not archive the change"),
  });
  const rows = liveChanges(changes.data).filter((change) => change.experiments.length === 0);
  if (rows.length === 0) return null;
  return (
    <section className="mt-4 grid gap-2" aria-label="Changes not tested yet">
      <div className="grid gap-0.5">
        <h2 className="text-base font-semibold">Changes not tested yet</h2>
        <p className="muted text-[13px]">Drafted from a pathway or tried in Explore. Each one can become an experiment.</p>
      </div>
      {error ? <p role="alert" className="danger text-sm">{error}</p> : null}
      <ul className="grid gap-2">
        {rows.map((change) => (
          <li key={change.id} className="panel change-draft flex min-w-0 flex-wrap items-center gap-3 px-4 py-3.5">
            <span className="min-w-0 flex-1 basis-72">
              <Link className="block truncate font-medium hover:underline" to={`/projects/${projectId}/changes/${change.id}`}>{changeLabel(change)}</Link>
              <span className="muted block text-sm [overflow-wrap:anywhere]">{origin(change)}</span>
            </span>
            <Link className={buttonVariants({ variant: "ghost" })} to={`/projects/${projectId}/explore?change=${change.id}`}><MessageSquare aria-hidden />Try in Explore</Link>
            <Link className={buttonVariants({ variant: "outline" })} to={`/projects/${projectId}/experiments/new?change=${change.id}`}><FlaskConical aria-hidden />Set up experiment</Link>
            <Button type="button" variant="ghost" size="icon-sm" aria-label={`Archive the change ${changeLabel(change)}`} disabled={archive.isPending} onClick={() => archive.mutate(change.id)}>
              <Archive aria-hidden />
            </Button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function origin(change: Change): string {
  return [
    describeCounts(change.counts),
    change.pathway ? `drafted from the pathway “${change.pathway.need}”` : "",
    change.conversations ? `tried in ${change.conversations} Explore conversation${change.conversations === 1 ? "" : "s"}` : "",
    momentText(change.created_at),
  ].filter(Boolean).join(" · ");
}
