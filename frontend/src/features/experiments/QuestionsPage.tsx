import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import { api, ApiError } from "@/api/client";
import { DIRECTNESS_HINT, DIRECTNESS_LABEL, ORIGIN_HINT, ORIGIN_LABEL, type DiscoverOverview } from "@/features/discover/types";
import type { Question } from "@/features/experiments/types";
import { Rate } from "@/components/widgets";
import type { EngineTarget, QuestionStats } from "@/features/observe/types";

type SortKey = "open" | "named" | "cited" | "text";

const SORTS: { key: SortKey; label: string; hint: string }[] = [
  { key: "named", label: "Named you", hint: "Share of live answers that write your name" },
  { key: "cited", label: "Cited you", hint: "Share of live answers that cite one of your pages" },
  { key: "open", label: "Open ground", hint: "Share of live answers with no competitor named or cited" },
];

function sortValue(key: SortKey, stats: QuestionStats | undefined): number | null {
  if (!stats || stats.runs === 0) return null;
  return key === "open" ? stats.openness : key === "named" ? stats.mention_rate : stats.citation_rate;
}

/** What a row says in place of its rates while there are none. */
function waitingText(stats: QuestionStats | undefined): string {
  if (!stats) return "Not observed on a real engine yet";
  if (stats.active) return `${stats.active} run${stats.active === 1 ? "" : "s"} in progress`;
  if (stats.other_mode_runs) return `No runs under the current search setting; ${stats.other_mode_runs} under the other`;
  return "No observation has completed";
}

export function QuestionsPage() {
  const { projectId = "" } = useParams();
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<{ id: string; text: string } | null>(null);
  const [sort, setSort] = useState<{ key: SortKey; descending: boolean }>({ key: "open", descending: true });
  const key = ["questions", projectId];

  const questions = useQuery({
    queryKey: key,
    queryFn: () => api<{ questions: Question[] }>(`/api/v1/projects/${projectId}/questions`),
  });
  const done = () => {
    setError("");
    void queryClient.invalidateQueries({ queryKey: key });
  };
  const fail = (fallback: string) => (err: unknown) => setError(err instanceof ApiError ? err.message : fallback);

  const add = useMutation({
    mutationFn: async (lines: string[]) => {
      for (const text of lines) {
        await api(`/api/v1/projects/${projectId}/questions`, { method: "POST", body: JSON.stringify({ text }) });
      }
    },
    onSuccess: () => {
      setDraft("");
      done();
    },
    onError: fail("Could not add the question"),
  });
  const save = useMutation({
    mutationFn: (row: { id: string; text: string }) =>
      api(`/api/v1/questions/${row.id}`, { method: "PATCH", body: JSON.stringify({ text: row.text }) }),
    onSuccess: () => {
      setEditing(null);
      done();
    },
    onError: fail("Could not save the question"),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/api/v1/questions/${id}`, { method: "DELETE" }),
    onSuccess: done,
    onError: fail("Could not remove the question"),
  });

  const stats = useQuery({
    queryKey: ["question-stats", projectId],
    queryFn: () => api<{ stats: Record<string, QuestionStats> }>(`/api/v1/projects/${projectId}/question-stats`),
    refetchInterval: (query) =>
      Object.values(query.state.data?.stats ?? {}).some((row) => row.active > 0) ? 3000 : false,
  });
  const observeAll = useMutation({
    mutationFn: () =>
      api<{ queued: number }>(`/api/v1/projects/${projectId}/observe`, { method: "POST", body: JSON.stringify({}) }),
    onSuccess: () => {
      setError("");
      void queryClient.invalidateQueries({ queryKey: ["question-stats", projectId] });
    },
    onError: fail("Could not queue the observations"),
  });

  const discover = useQuery({
    queryKey: ["discover", projectId],
    queryFn: () => api<DiscoverOverview>(`/api/v1/projects/${projectId}/discover`),
  });
  // Search words engines ran are counted apart from the questions written for the project.
  const searches = discover.data?.candidates_by_origin.mined ?? 0;
  const waiting = (discover.data?.candidates ?? 0) - searches;

  const engines = useQuery({
    queryKey: ["engine-targets"],
    queryFn: () => api<{ targets: EngineTarget[] }>("/api/v1/engine-targets"),
  });

  const lines = draft.split("\n").map((line) => line.trim()).filter(Boolean);
  const all = stats.data?.stats ?? {};
  // One column per engine that has answered at least one of these questions.
  const observedTargets = new Set(Object.values(all).flatMap((row) => Object.keys(row.targets)));
  const columns = (engines.data?.targets ?? []).filter((target) => observedTargets.has(target.key));
  // Unobserved questions always sort last; equal values keep the order the questions were added in.
  const rows = [...(questions.data?.questions ?? [])].sort((first, second) => {
    if (sort.key === "text") return first.text.localeCompare(second.text) * (sort.descending ? -1 : 1);
    const a = sortValue(sort.key, all[first.id]);
    const b = sortValue(sort.key, all[second.id]);
    if (a === null || b === null) return a === b ? 0 : a === null ? 1 : -1;
    return sort.descending ? b - a : a - b;
  });

  function sortBy(key: SortKey) {
    setSort((current) => (current.key === key ? { key, descending: !current.descending } : { key, descending: key !== "text" }));
  }
  const ariaSort = (key: SortKey) => (sort.key !== key ? "none" : sort.descending ? "descending" : "ascending");

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (lines.length) add.mutate(lines);
  }

  return (
    <div className="page">
      <div className="page-wide">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="page-title">Questions</h1>
          <div className="flex gap-2">
            <button
              type="button"
              className="btn"
              disabled={observeAll.isPending || (questions.data?.questions.length ?? 0) === 0}
              onClick={() => observeAll.mutate()}
              title="Ask every question on each configured AI engine. Each run calls a paid API."
            >
              Observe all
            </button>
            <Link className="btn" to={`/projects/${projectId}/experiments/new`}>New experiment</Link>
          </div>
        </div>
        <p className="muted text-sm">
          The customer questions you want to be the answer to. An experiment runs a set of them in two worlds.
          A verdict needs at least five.
        </p>
        {waiting || searches ? (
          <p className="text-sm" role="status">
            <Link className="link" to={`/projects/${projectId}/discover`}>
              {waiting
                ? `${waiting} candidate question${waiting === 1 ? "" : "s"} to review`
                : `${searches} engine search${searches === 1 ? "" : "es"} to look through`}
            </Link>{" "}
            in Discover{waiting && searches ? `, and ${searches} engine search${searches === 1 ? "" : "es"}` : ""}.
          </p>
        ) : null}
        <form onSubmit={onSubmit} className="panel grid gap-3 p-4" aria-label="Add questions">
          <label className="text-[13px] font-medium" htmlFor="new-questions">
            Add questions, one per line
            <textarea
              id="new-questions"
              className="mt-1.5 min-h-24 w-full rounded-lg border bg-[var(--surface)] px-3 py-2 text-sm"
              placeholder={"What is the best CRM for a five-person startup?\nHow do I keep sales emails in sync with my pipeline?"}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
            />
          </label>
          <button type="submit" className="btn btn-primary w-fit" disabled={!lines.length || add.isPending}>
            {lines.length > 1 ? `Add ${lines.length} questions` : "Add question"}
          </button>
        </form>
        {error ? <p role="alert" className="danger text-sm">{error}</p> : null}
        {questions.isPending ? <p className="muted text-sm">Loading…</p> : null}
        {questions.isSuccess && rows.length === 0 ? <p className="muted text-sm">No questions yet.</p> : null}
        {rows.length ? (
          <section className="panel overflow-x-auto p-4" aria-label="Questions" tabIndex={0}>
            <table className="result-table">
              <thead>
                <tr>
                  <th scope="col" aria-sort={ariaSort("text")}>
                    <button type="button" className="sort-btn" onClick={() => sortBy("text")}>Question</button>
                  </th>
                  {SORTS.map((column) => (
                    <th key={column.key} scope="col" aria-sort={ariaSort(column.key)} title={column.hint}>
                      <button type="button" className="sort-btn" onClick={() => sortBy(column.key)}>{column.label}</button>
                    </th>
                  ))}
                  {columns.map((target) => (
                    <th key={target.key} scope="col" title={`${target.label}: share of its answers that cite you`}>{target.engine}</th>
                  ))}
                  <th scope="col"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const observed = all[row.id];
                  const measured = observed && observed.runs > 0;
                  return (
                    <tr key={row.id}>
                      <th scope="row" className="min-w-[240px] font-normal">
                        {editing?.id === row.id ? (
                          <form
                            className="flex min-w-0 flex-wrap gap-2"
                            onSubmit={(event) => {
                              event.preventDefault();
                              save.mutate(editing);
                            }}
                          >
                            <label className="sr-only" htmlFor={`question-${row.id}`}>Question text</label>
                            <input
                              id={`question-${row.id}`}
                              autoFocus
                              className="h-9 min-w-0 flex-1 rounded-lg border bg-[var(--surface)] px-3 text-sm"
                              value={editing.text}
                              onChange={(event) => setEditing({ id: row.id, text: event.target.value })}
                            />
                            <button type="submit" className="btn btn-primary" disabled={save.isPending || !editing.text.trim()}>Save</button>
                            <button type="button" className="btn" onClick={() => setEditing(null)}>Cancel</button>
                          </form>
                        ) : (
                          <>
                            <Link className="hover:underline" to={`/projects/${projectId}/questions/${row.id}`}>{row.text}</Link>
                            <span className="mt-1 flex flex-wrap items-center gap-1 text-xs">
                              {row.origin !== "manual" ? <span className="class-pill" title={ORIGIN_HINT[row.origin]}>{ORIGIN_LABEL[row.origin] ?? row.origin}</span> : null}
                              {row.directness ? (
                                <span className={`class-pill directness-${row.directness}`} title={DIRECTNESS_HINT[row.directness]}>{DIRECTNESS_LABEL[row.directness]}</span>
                              ) : null}
                              {row.need ? <span className="muted">Need: {row.need.text}</span> : null}
                            </span>
                          </>
                        )}
                      </th>
                      {measured ? (
                        <>
                          <td><Rate value={observed.mention_rate} runs={observed.runs} /></td>
                          <td><Rate value={observed.citation_rate} runs={observed.runs} /></td>
                          <td>{observed.openness === null ? <span className="muted" title="Add a competitor in Settings to measure this">–</span> : <Rate value={observed.openness} runs={observed.runs} />}</td>
                        </>
                      ) : (
                        <td colSpan={3} className="muted">{waitingText(observed)}</td>
                      )}
                      {columns.map((target) => {
                        const cell = observed?.targets[target.key];
                        return (
                          <td key={target.key}>
                            {cell && cell.runs > 0
                              ? <Rate value={cell.citation_rate} runs={cell.runs} />
                              : cell?.active
                                ? <span className="muted">{cell.active} in progress</span>
                                : <span className="muted">–</span>}
                          </td>
                        );
                      })}
                      <td className="whitespace-nowrap text-right">
                        <button type="button" className="btn-quiet" aria-label={`Edit: ${row.text}`} onClick={() => setEditing({ id: row.id, text: row.text })}>Edit</button>
                        <button type="button" className="btn-quiet" aria-label={`Remove: ${row.text}`} disabled={remove.isPending} onClick={() => remove.mutate(row.id)}>Remove</button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            {columns.length ? (
              <p className="muted mt-3 text-xs">
                Rates come from answers by real AI engines; each engine's column is how often it cited you. Open ground sorts first.
              </p>
            ) : null}
          </section>
        ) : null}
      </div>
    </div>
  );
}
