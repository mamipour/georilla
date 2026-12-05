import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { api, ApiError } from "@/api/client";

type World = {
  id: string;
  project_id: string;
  name: string;
  is_default?: boolean;
  archived_at: string | null;
  created_at: string;
};

export function WorldsPage() {
  const { projectId = "" } = useParams();
  const queryClient = useQueryClient();
  const [error, setError] = useState("");
  const [newName, setNewName] = useState("");

  const worlds = useQuery({
    queryKey: ["worlds", projectId],
    queryFn: () => api<{ worlds: World[] }>(`/api/v1/projects/${projectId}/worlds`),
  });

  const createWorld = useMutation({
    mutationFn: () =>
      api<World>(`/api/v1/projects/${projectId}/worlds`, {
        method: "POST",
        body: JSON.stringify({ name: newName.trim() }),
      }),
    onSuccess: () => {
      setError("");
      setNewName("");
      void queryClient.invalidateQueries({ queryKey: ["worlds", projectId] });
    },
    onError: (err) =>
      setError(err instanceof ApiError ? err.message : "Could not create world"),
  });

  const archiveWorld = useMutation({
    mutationFn: (worldId: string) =>
      api(`/api/v1/worlds/${worldId}`, { method: "DELETE" }),
    onSuccess: () => {
      setError("");
      void queryClient.invalidateQueries({ queryKey: ["worlds", projectId] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not archive world"),
  });

  const rows = worlds.data?.worlds ?? [];
  const live = rows.filter((w) => !w.archived_at);
  const archived = rows.filter((w) => w.archived_at);
  const [showArchived, setShowArchived] = useState(false);

  return (
    <div className="page">
      <div className="page-wide">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="page-title">Worlds</h1>
          <form
            className="flex gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              createWorld.mutate();
            }}
          >
            <label className="sr-only" htmlFor="new-world-name">New world name</label>
            <input
              id="new-world-name"
              className="h-9 rounded-lg border bg-[var(--surface)] px-3 text-sm"
              placeholder="Name, e.g. With comparison page"
              value={newName}
              onChange={(event) => setNewName(event.target.value)}
            />
            <button type="submit" className="btn btn-primary" disabled={createWorld.isPending}>
              New world
            </button>
          </form>
        </div>
        <p className="muted text-sm">
          A world holds the rules that shape what a research run sees — search injections,
          overrides, page patches and mock pages.
        </p>
        {error ? <p role="alert" className="danger text-sm">{error}</p> : null}
        {worlds.isPending ? <p className="muted text-sm">Loading…</p> : null}
        {!worlds.isPending && live.length === 0 ? (
          <p className="panel p-6 text-sm">
            No worlds yet. Click <strong>New world</strong> to create one, then add rules to it.
          </p>
        ) : null}
        <ul className="grid gap-2">
          {live.map((world) => (
            <li key={world.id}>
              <div className="panel flex flex-wrap items-center gap-3 p-4">
                <Link
                  className="min-w-0 flex-1 font-medium hover:underline"
                  to={`/projects/${projectId}/worlds/${world.id}`}
                >
                  {world.name}
                </Link>
                <span className="muted text-sm">
                  {new Date(world.created_at).toLocaleString(undefined, {
                    dateStyle: "medium",
                    timeStyle: "short",
                  })}
                </span>
                {world.is_default ? (
                  <span className="muted text-sm">Default</span>
                ) : (
                  <button
                    type="button"
                    className="btn shrink-0"
                    disabled={archiveWorld.isPending}
                    onClick={() => archiveWorld.mutate(world.id)}
                  >
                    Archive
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
        {archived.length ? (
          <section className="mt-6 grid gap-2" aria-label="Archived worlds">
            <button
              type="button"
              className="btn-quiet w-fit"
              aria-expanded={showArchived}
              onClick={() => setShowArchived((v) => !v)}
            >
              {showArchived ? "Hide" : "Show"} archived ({archived.length})
            </button>
            {showArchived ? (
              <ul className="grid gap-2">
                {archived.map((world) => (
                  <li key={world.id} className="panel flex flex-wrap items-center gap-3 p-4 opacity-70">
                    <span className="min-w-0 flex-1 font-medium">{world.name}</span>
                    <span className="muted text-sm">archived</span>
                  </li>
                ))}
              </ul>
            ) : null}
          </section>
        ) : null}
      </div>
    </div>
  );
}
