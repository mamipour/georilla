import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Check, FlaskConical, MessageSquare, Pencil, X } from "lucide-react";
import { useState } from "react";
import { Link, Navigate, useParams } from "react-router";
import { api, ApiError } from "@/api/client";
import { Button, buttonVariants } from "@/components/Button";
import { ChangeEditor } from "@/features/changes/ChangeEditor";
import { AS_IT_IS, changeLabel, useChanges, type World } from "@/features/changes/changes";
import { SavedSearches } from "@/features/changes/SavedSearches";

/** One change on its own page: what it does, how often each part fired, and where it is tested.
 *  The same address serves the default world, shown as the web as it is. */
export function ChangePage() {
  const { projectId = "", worldId = "" } = useParams();
  const queryClient = useQueryClient();
  const [error, setError] = useState("");
  const [renaming, setRenaming] = useState(false);
  const [nameValue, setNameValue] = useState("");

  const world = useQuery({ queryKey: ["world", worldId], queryFn: () => api<World>(`/api/v1/worlds/${worldId}`) });
  const changes = useChanges(projectId);
  const change = changes.data?.find((row) => row.id === worldId);

  const rename = useMutation({
    mutationFn: (name: string) => api<World>(`/api/v1/worlds/${worldId}`, { method: "PATCH", body: JSON.stringify({ name }) }),
    onSuccess: () => {
      setRenaming(false);
      void queryClient.invalidateQueries({ queryKey: ["world", worldId] });
      void queryClient.invalidateQueries({ queryKey: ["changes", projectId] });
      void queryClient.invalidateQueries({ queryKey: ["worlds", projectId] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not rename"),
  });

  const isDefault = Boolean(world.data?.is_default);
  const title = isDefault ? AS_IT_IS : change ? changeLabel(change) : (world.data?.name ?? "Change");
  const tested = change?.experiments ?? [];

  return (
    <div className="page">
      <div className="page-narrow">
        <Link className="link inline-flex w-fit items-center gap-1 text-sm" to={`/projects/${projectId}/experiments`}>
          <ArrowLeft aria-hidden size={14} />Experiments
        </Link>
        <div className="flex flex-wrap items-center gap-3">
          {renaming ? (
            <form className="flex min-w-0 flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); if (nameValue.trim()) rename.mutate(nameValue.trim()); }}>
              <label className="sr-only" htmlFor="change-name">Name of this change</label>
              <input id="change-name" autoFocus className="h-9 min-w-0 rounded-lg border bg-[var(--surface)] px-3 text-lg font-medium" value={nameValue} onChange={(e) => setNameValue(e.target.value)} />
              <Button type="submit" variant="default" disabled={rename.isPending}><Check aria-hidden />Save</Button>
              <Button type="button" variant="secondary" onClick={() => setRenaming(false)}><X aria-hidden />Cancel</Button>
            </form>
          ) : (
            <>
              <h1 className="page-title mb-0 min-w-0 [overflow-wrap:anywhere]">{title}</h1>
              {!isDefault && change && tested.length === 0 ? (
                <Button type="button" variant="outline" onClick={() => { setNameValue(world.data?.name ?? ""); setRenaming(true); }}><Pencil aria-hidden />Rename</Button>
              ) : null}
            </>
          )}
        </div>
        {error ? <p role="alert" className="danger text-sm">{error}</p> : null}

        {isDefault ? (
          <p className="muted text-sm">
            This is the web with nothing changed. Every experiment compares a change with it, and observations on real engines always use it.
          </p>
        ) : change ? (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
            {tested.length ? (
              <p>
                Tested in{" "}
                {tested.map((experiment, index) => (
                  <span key={experiment.id}>
                    {index ? ", " : ""}
                    <Link className="link" to={`/projects/${projectId}/experiments/${experiment.id}`}>{experiment.name}</Link>
                  </span>
                ))}
                . An experiment keeps the changes it started with, so edits here only affect experiments not yet started.
              </p>
            ) : (
              <>
                <p className="muted">Not tested yet.</p>
                <Link className={buttonVariants({ variant: "default" })} to={`/projects/${projectId}/experiments/new?change=${worldId}`}><FlaskConical aria-hidden />Set up experiment</Link>
              </>
            )}
            <Link className={buttonVariants({ variant: "outline" })} to={`/projects/${projectId}/explore?change=${worldId}`}><MessageSquare aria-hidden />Try in Explore</Link>
            {change.pathway ? (
              <p className="muted basis-full">
                Drafted from the pathway <Link className="link" to={`/projects/${projectId}/pathways/${change.pathway.id}`}>{change.pathway.need}</Link>.
              </p>
            ) : null}
            {change.archived_at ? <p className="notice basis-full">This change is archived. It is kept for the experiments and answers that used it.</p> : null}
          </div>
        ) : null}

        {world.data ? (
          <section className="panel grid gap-3.5 p-5" aria-label="What this change does">
            <h2 className="text-base font-semibold">{isDefault ? "Changes" : "What this change does"}</h2>
            <ChangeEditor projectId={projectId} worldId={worldId} showActivity canAdd={!isDefault} />
          </section>
        ) : null}

        {world.data ? (
          <details className="panel p-5">
            <summary className="cursor-pointer text-sm font-medium">Saved searches</summary>
            <div className="mt-4"><SavedSearches worldId={worldId} /></div>
          </details>
        ) : null}
        {world.isError ? <Navigate to={`/projects/${projectId}/experiments`} replace /> : null}
      </div>
    </div>
  );
}

/** Old addresses: /worlds/:id is now /changes/:id. */
export function WorldRedirect() {
  const { projectId = "", worldId = "" } = useParams();
  return <Navigate to={`/projects/${projectId}/changes/${worldId}`} replace />;
}

export function WorldsRedirect() {
  const { projectId = "" } = useParams();
  return <Navigate to={`/projects/${projectId}/experiments`} replace />;
}
