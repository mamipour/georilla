import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, X } from "lucide-react";
import { useState } from "react";
import { api, ApiError } from "@/api/client";
import { Button } from "@/components/Button";
import { FieldRow, FormActions, INPUT, type CacheEntry } from "@/features/changes/ruleForms";

/** The search results a world keeps, so a repeated search reads the same list. */
export function SavedSearches({ worldId }: { worldId: string }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");
  const [expanded, setExpanded] = useState<string | null>(null);

  const list = useQuery({
    queryKey: ["search-cache", worldId],
    queryFn: () =>
      api<{ entries: CacheEntry[] }>(`/api/v1/worlds/${worldId}/search-cache`),
  });

  const remove = useMutation({
    mutationFn: (id: string) =>
      api(`/api/v1/worlds/${worldId}/search-cache/${id}`, { method: "DELETE" }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["search-cache", worldId] }),
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not delete"),
  });

  const seed = useMutation({
    mutationFn: (body: { query: string; results: { url: string; title: string; snippet: string }[] }) =>
      api(`/api/v1/worlds/${worldId}/search-cache`, {
        method: "POST",
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      setOpen(false);
      setError("");
      void queryClient.invalidateQueries({ queryKey: ["search-cache", worldId] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not save"),
  });

  const rows = list.data?.entries ?? [];

  return (
    <section aria-label="Saved searches">
      <div className="mb-4 flex flex-wrap items-start gap-3">
        <p className="muted min-w-0 flex-1 text-sm">
          Search results kept here are reused when a run searches the same words, so answers can be compared.
          They are saved automatically; an experiment keeps its own copy.
        </p>
        <Button type="button" variant="outline" onClick={() => setOpen(true)}><Plus aria-hidden />Add a saved search</Button>
      </div>
      {error ? <p role="alert" className="danger mb-3 text-sm">{error}</p> : null}
      {open ? (
        <SeedForm
          pending={seed.isPending}
          onSave={(b) => seed.mutate(b)}
          onCancel={() => setOpen(false)}
        />
      ) : null}
      {rows.length === 0 && !list.isPending ? (
        <p className="muted text-sm">No saved searches.</p>
      ) : null}
      <ul className="grid gap-2">
        {rows.map((row) => (
          <li key={row.id} className="panel p-4">
            <div className="flex items-center gap-3">
              <button
                type="button"
                className="min-w-0 flex-1 text-left text-sm font-medium"
                onClick={() => setExpanded(expanded === row.id ? null : row.id)}
              >
                {row.query}
              </button>
              <span className="muted text-xs">{row.results.length} result{row.results.length !== 1 ? "s" : ""}</span>
              <span className="muted text-xs">{row.source}</span>
              <Button
                type="button"
                variant="outline"
                aria-label="Delete cache entry"
                disabled={remove.isPending}
                onClick={() => remove.mutate(row.id)}
              >
                <X aria-hidden size={14} />
              </Button>
            </div>
            {expanded === row.id ? (
              <ol className="mt-3 grid gap-2">
                {row.results.map((result, i) => (
                  <li key={result.url} className="flex gap-2 text-sm">
                    <span className="muted shrink-0">{i + 1}.</span>
                    <div className="min-w-0 grid gap-0.5">
                      <a href={result.url} className="link truncate" target="_blank" rel="noreferrer">
                        {result.title || result.url}
                      </a>
                      {result.snippet ? <p className="muted line-clamp-2">{result.snippet}</p> : null}
                    </div>
                  </li>
                ))}
              </ol>
            ) : null}
          </li>
        ))}
      </ul>
    </section>
  );
}

function SeedForm({
  pending,
  onSave,
  onCancel,
}: {
  pending: boolean;
  onSave: (body: { query: string; results: { url: string; title: string; snippet: string }[] }) => void;
  onCancel: () => void;
}) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<{ url: string; title: string; snippet: string }[]>([
    { url: "", title: "", snippet: "" },
  ]);

  function updateResult(
    index: number,
    field: "url" | "title" | "snippet",
    value: string,
  ) {
    setResults((prev) => prev.map((r, i) => (i === index ? { ...r, [field]: value } : r)));
  }

  return (
    <form
      className="panel mb-4 grid gap-3 p-4"
      onSubmit={(e) => {
        e.preventDefault();
        onSave({ query, results: results.filter((r) => r.url) });
      }}
    >
      <FieldRow label="Query">
        <input
          className={INPUT}
          required
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="site:example.com product review"
        />
      </FieldRow>
      <div className="grid gap-3">
        {results.map((result, i) => (
          <fieldset key={i} className="rounded-lg border p-3">
            <legend className="text-xs font-medium text-[var(--muted)]">Result {i + 1}</legend>
            <div className="grid gap-2">
              <input
                className={INPUT}
                placeholder="URL"
                value={result.url}
                onChange={(e) => updateResult(i, "url", e.target.value)}
              />
              <input
                className={INPUT}
                placeholder="Title"
                value={result.title}
                onChange={(e) => updateResult(i, "title", e.target.value)}
              />
              <input
                className={INPUT}
                placeholder="Snippet"
                value={result.snippet}
                onChange={(e) => updateResult(i, "snippet", e.target.value)}
              />
            </div>
          </fieldset>
        ))}
        <Button
          type="button"
          variant="outline" className="w-fit"
          onClick={() => setResults((prev) => [...prev, { url: "", title: "", snippet: "" }])}
        >
          <Plus aria-hidden />
          Add result
        </Button>
      </div>
      <FormActions pending={pending} onCancel={onCancel}  />
    </form>
  );
}
