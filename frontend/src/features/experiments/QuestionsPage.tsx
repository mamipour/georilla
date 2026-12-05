import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import { api, ApiError } from "@/api/client";
import type { Question } from "@/features/experiments/types";
import { rate, type QuestionStats } from "@/features/observe/types";

/** One line of live results under a question, or what is missing. */
function ObservedLine({ stats }: { stats: QuestionStats | undefined }) {
  if (!stats) return <p className="muted mt-0.5 text-xs">Not observed on a real engine yet.</p>;
  if (stats.runs === 0) {
    return (
      <p className="muted mt-0.5 text-xs">
        {stats.active
          ? `Observing: ${stats.active} run${stats.active === 1 ? "" : "s"} in progress.`
          : stats.other_mode_runs
            ? `No runs under the current search setting; ${stats.other_mode_runs} under the other.`
            : "No observation has completed."}
      </p>
    );
  }
  return (
    <p className="muted mt-0.5 text-xs">
      Live: named you {rate(stats.mention_rate, stats.runs)} · cited you {rate(stats.citation_rate, stats.runs)}
      {stats.openness === null ? "" : ` · open ground ${rate(stats.openness, stats.runs)}`}
      {stats.active ? ` · ${stats.active} more in progress` : ""}
    </p>
  );
}

export function QuestionsPage() {
  const { projectId = "" } = useParams();
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<{ id: string; text: string } | null>(null);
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

  const lines = draft.split("\n").map((line) => line.trim()).filter(Boolean);
  const rows = questions.data?.questions ?? [];

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (lines.length) add.mutate(lines);
  }

  return (
    <div className="page">
      <div className="page-narrow">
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
        <ul className="grid gap-2" aria-label="Questions">
          {rows.map((row) => (
            <li key={row.id} className="panel flex flex-wrap items-center gap-3 p-4">
              {editing?.id === row.id ? (
                <form
                  className="flex min-w-0 flex-1 flex-wrap gap-2"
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
                  <div className="min-w-0 flex-1">
                    <Link className="text-sm hover:underline" to={`/projects/${projectId}/questions/${row.id}`}>{row.text}</Link>
                    <ObservedLine stats={stats.data?.stats[row.id]} />
                  </div>
                  <button type="button" className="btn-quiet" aria-label={`Edit: ${row.text}`} onClick={() => setEditing({ id: row.id, text: row.text })}>Edit</button>
                  <button type="button" className="btn-quiet" aria-label={`Remove: ${row.text}`} disabled={remove.isPending} onClick={() => remove.mutate(row.id)}>Remove</button>
                </>
              )}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
