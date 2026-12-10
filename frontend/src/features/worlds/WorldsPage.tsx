import { Archive, Plus } from "lucide-react";
import { momentText } from "@/lib/dates";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { api, ApiError } from "@/api/client";
import { PageHeading } from "@/components/sections";
import { Button } from "@/components/Button";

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
          <PageHeading section="worlds">Worlds</PageHeading>
          <form
            className="flex min-w-0 max-w-full gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              createWorld.mutate();
            }}
          >
            <label className="sr-only" htmlFor="new-world-name">New world name</label>
            <input
              id="new-world-name"
              className="h-8 w-64 min-w-0 flex-1 rounded-full border bg-[var(--surface)] px-3 text-sm"
              placeholder="Name, e.g. With comparison page"
              value={newName}
              onChange={(event) => setNewName(event.target.value)}
            />
            <Button type="submit" variant="default" disabled={createWorld.isPending}><Plus aria-hidden />
              New world
            </Button>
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
                  className="min-w-0 flex-1 basis-full font-medium hover:underline sm:basis-0 [overflow-wrap:anywhere]"
                  to={`/projects/${projectId}/worlds/${world.id}`}
                >
                  {world.name}
                </Link>
                <span className="muted text-sm">
                  {momentText(world.created_at)}
                </span>
                {world.is_default ? (
                  <span className="muted text-sm">Default</span>
                ) : (
                  <Button
                    type="button"
                    variant="outline"
                    disabled={archiveWorld.isPending}
                    onClick={() => archiveWorld.mutate(world.id)}
                  ><Archive aria-hidden />
                    Archive
                  </Button>
                )}
              </div>
            </li>
          ))}
        </ul>
        {archived.length ? (
          <section className="mt-6 grid gap-2" aria-label="Archived worlds">
            <Button
              type="button"
              variant="ghost" size="sm" className="w-fit"
              aria-expanded={showArchived}
              onClick={() => setShowArchived((v) => !v)}
            >
              {showArchived ? "Hide" : "Show"} archived ({archived.length})
            </Button>
            {showArchived ? (
              <ul className="grid gap-2">
                {archived.map((world) => (
                  <li key={world.id} className="panel flex flex-wrap items-center gap-3 p-4 opacity-70">
                    <span className="min-w-0 flex-1 basis-full font-medium sm:basis-0 [overflow-wrap:anywhere]">{world.name}</span>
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
