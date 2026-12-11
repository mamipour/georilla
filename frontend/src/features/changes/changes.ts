import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";

/** A change is one set of edits to what an engine sees: a page of yours that does not exist yet,
 *  a rewrite, a result put into a search. Underneath it is a world other than the project's default;
 *  the default world is "the web as it is". */

export type Counts = { injections: number; overrides: number; page_patches: number; mock_pages: number };

export type Change = {
  id: string;
  name: string;
  archived_at: string | null;
  created_at: string;
  counts: Counts;
  experiments: { id: string; name: string; status: string }[];
  pathway: { id: string; need: string } | null;
  conversations: number;
};

export type World = { id: string; project_id?: string; name: string; is_default?: boolean; archived_at: string | null };

export const AS_IT_IS = "The web as it is";

export function useChanges(projectId: string | undefined) {
  return useQuery({
    queryKey: ["changes", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api<{ changes: Change[] }>(`/api/v1/projects/${projectId}/changes`),
    select: (data) => data.changes,
  });
}

/** The project's default world: the web with nothing changed. */
export function useDefaultWorld(projectId: string | undefined) {
  return useQuery({
    queryKey: ["worlds", projectId],
    enabled: Boolean(projectId),
    queryFn: () => api<{ worlds: World[] }>(`/api/v1/projects/${projectId}/worlds`),
    select: (data) => data.worlds.find((world) => world.is_default) ?? data.worlds[0],
  });
}

/** A new change starts as a copy of the web as it is, so it reads the same saved searches. */
export function createChange(defaultWorldId: string, name: string) {
  return api<World>(`/api/v1/worlds/${defaultWorldId}/copy`, { method: "POST", body: JSON.stringify({ name }) });
}

/** What people call a change: the experiment that tests it, or its own name until one does. */
export const changeLabel = (change: Change) => change.experiments[0]?.name ?? change.name;

/** Changes still in use: not archived. */
export const liveChanges = (changes: Change[] | undefined) => (changes ?? []).filter((change) => !change.archived_at);

const count = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;

/** "Adds 1 page and 1 search result, rewrites 1 page". Empty counts read "No change". */
export function describeCounts(counts: Counts | undefined): string {
  if (!counts) return "";
  const adds = [
    counts.mock_pages ? count(counts.mock_pages, "page") : "",
    counts.injections ? count(counts.injections, "search result") : "",
  ].filter(Boolean);
  const parts = [
    adds.length ? `adds ${adds.join(" and ")}` : "",
    counts.page_patches ? `rewrites ${count(counts.page_patches, "page")}` : "",
    counts.overrides ? `rewords ${count(counts.overrides, "listing")}` : "",
  ].filter(Boolean);
  if (!parts.length) return "No change";
  const text = parts.join(", ");
  return text[0].toUpperCase() + text.slice(1);
}

export const totalRules = (counts: Counts | undefined) =>
  counts ? counts.injections + counts.overrides + counts.page_patches + counts.mock_pages : 0;
