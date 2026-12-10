import { Check, Pencil, X } from "lucide-react";
import { Select } from "@/components/Select";
import { markdown } from "@codemirror/lang-markdown";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import CodeMirror from "@uiw/react-codemirror";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { api, ApiError } from "@/api/client";
import { SearchResultEditor } from "@/features/conversation/searchEdits";
import { searchBrief, searchOperations } from "@/features/conversation/searchOperations";
import type { TraceResult, TraceStep } from "@/features/conversation/stream";
import { Button } from "@/components/Button";
import { Tooltip } from "@/components/Tooltip";

type World = { id: string; name: string; is_default?: boolean };
type UrlRule = { id: string; url: string };

const COPY = "__copy__";

export function StepDetail({
  step,
  mode,
  projectId,
  worldId,
  onClose,
}: {
  step: TraceStep;
  mode?: string;
  projectId?: string;
  worldId?: string | null;
  onClose: () => void;
}) {
  const exposure = step.exposure === "disclosed_after" ? "Disclosed after" : "Delivered to model";
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    closeRef.current?.focus();
  }, [step.seq]);
  useEffect(() => {
    function onKey(event: globalThis.KeyboardEvent) {
      if (event.key !== "Escape") return;
      const target = event.target;
      if (target instanceof Element && target.closest(".row-actions, .cm-editor, input, textarea")) return;
      onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  const canSave = Boolean(projectId && worldId);
  return (
    <aside className="flex min-h-0 w-full min-w-0 flex-1 flex-col overflow-hidden bg-[var(--surface)] shadow-[-12px_0_40px_rgba(20,24,31,0.06)] max-md:fixed max-md:inset-0 max-md:z-20" aria-label="Step detail">
      <div className="flex h-14 items-center justify-between border-b border-black/5 px-4">
        <h2 className="text-sm font-medium tracking-[-0.02em]">Step {step.seq}</h2>
        <Button ref={closeRef} type="button" variant="outline" className="icon-plain" onClick={onClose}><X aria-hidden />Close</Button>
      </div>
      <div className="step-scroll min-h-0 min-w-0 flex-1 px-4 py-4 text-sm">
        <p className="muted">{exposure}{mode ? ` · ${mode}` : ""}{step.status !== "delivered" && step.status !== "disclosed" ? ` · ${step.status}` : ""}</p>
        {step.kind === "search" ? (
          <SearchDetail key={step.seq} step={step} projectId={canSave ? projectId : undefined} worldId={worldId ?? undefined} />
        ) : null}
        {step.kind === "find" ? <FindDetail step={step} /> : null}
        {step.kind === "open" || step.kind === "read" ? (
          <PageDetail key={step.seq} step={step} projectId={canSave ? projectId : undefined} worldId={worldId ?? undefined} />
        ) : null}
      </div>
    </aside>
  );
}

// ─── Search step ──────────────────────────────────────────────────────────────

type Planned =
  | { kind: "override"; url: string; title: string; snippet: string }
  | { kind: "injection"; url: string; title: string; snippet: string; position: number };

/** The rules that reproduce the edits: a changed listing is an override, a new row is an injection. */
export function plannedRules(original: TraceResult[], edited: TraceResult[]): Planned[] {
  const planned: Planned[] = [];
  for (const operation of searchOperations(original, edited)) {
    if (operation.op === "replace") {
      planned.push({ kind: "override", url: String(operation.url), title: String(operation.title ?? ""), snippet: String(operation.snippet ?? "") });
    } else if (operation.op === "insert") {
      const row = operation.result as { url: string; title: string; snippet: string };
      planned.push({ kind: "injection", url: row.url, title: row.title, snippet: row.snippet, position: Number(operation.index) + 1 });
    }
  }
  return planned;
}

function SearchDetail({ step, projectId, worldId }: { step: TraceStep; projectId?: string; worldId?: string }) {
  const queries = step.queries?.filter(Boolean) ?? [];
  const original = step.results ?? [];
  const [rows, setRows] = useState<TraceResult[]>(original);
  const [editing, setEditing] = useState(false);
  const query = step.query || queries[0] || "";
  const planned = editing ? plannedRules(original, rows) : [];

  return (
    <div className="mt-3 grid min-w-0 grid-cols-1 gap-4">
      {queries.length ? <p>Queries: {queries.join(" · ")}</p> : null}
      {editing ? (
        <SearchResultEditor rows={rows} reorder={false} onChange={(next) => setRows(next.map(traceRow))} />
      ) : (
        <ResultList title="Delivered" rows={original} />
      )}
      {projectId && worldId && step.status === "delivered" ? (
        editing ? (
          <SaveRules
            projectId={projectId}
            worldId={worldId}
            summary={describe(planned)}
            empty="Change a title or snippet, or insert a result, to create rules."
            ready={planned.length > 0 && planned.every((rule) => rule.url.trim())}
            onCancel={() => {
              setRows(original);
              setEditing(false);
            }}
            save={async (target) => {
              for (const rule of planned) {
                if (rule.kind === "override") {
                  await upsertByUrl(target, "overrides", "overrides", rule.url, { title: rule.title, snippet: rule.snippet });
                } else {
                  await api(`/api/v1/worlds/${target}/injections`, {
                    method: "POST",
                    body: JSON.stringify({ topic: query, url: rule.url, title: rule.title, snippet: rule.snippet, position: rule.position }),
                  });
                }
              }
            }}
          />
        ) : (
          <Tooltip content="Rewrite a listing or insert a result, then save the change as rules in a world. Removing and reordering results are not available, because no rule does that.">
            <Button type="button" variant="outline" className="w-fit" onClick={() => setEditing(true)}><Pencil aria-hidden />Edit what the model saw</Button>
          </Tooltip>
        )
      ) : null}
      {step.original?.length ? <ResultList title="Original, before this world's rules" rows={step.original} /> : null}
    </div>
  );
}

function describe(planned: Planned[]): string {
  const overrides = planned.filter((rule) => rule.kind === "override").length;
  const injections = planned.length - overrides;
  const parts = [];
  if (overrides) parts.push(`${overrides} listing rewrite${overrides === 1 ? "" : "s"}`);
  if (injections) parts.push(`${injections} injected result${injections === 1 ? "" : "s"}`);
  return parts.join(" and ");
}

/** Create a URL-keyed rule, or update the live one when the world already has it. */
async function upsertByUrl(worldId: string, path: string, key: string, url: string, body: Record<string, unknown>) {
  try {
    await api(`/api/v1/worlds/${worldId}/${path}`, { method: "POST", body: JSON.stringify({ url, ...body }) });
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 409) throw error;
    const listed = await api<Record<string, UrlRule[]>>(`/api/v1/worlds/${worldId}/${path}`);
    const existing = (listed[key] ?? []).find((rule) => rule.url === url);
    if (!existing) throw error;
    await api(`/api/v1/worlds/${worldId}/${path}/${existing.id}`, { method: "PATCH", body: JSON.stringify(body) });
  }
}

function SaveRules({
  projectId,
  worldId,
  summary,
  empty,
  ready,
  save,
  onCancel,
}: {
  projectId: string;
  worldId: string;
  summary: string;
  empty: string;
  ready: boolean;
  save: (targetWorldId: string) => Promise<void>;
  onCancel: () => void;
}) {
  const queryClient = useQueryClient();
  const worlds = useQuery({
    queryKey: ["worlds", projectId],
    queryFn: () => api<{ worlds: World[] }>(`/api/v1/projects/${projectId}/worlds`),
  });
  const list = worlds.data?.worlds ?? [];
  const current = list.find((world) => world.id === worldId);
  // Saving into the default world changes every later run, so a copy is the default target.
  const fallback = current && !current.is_default ? current.id : (list.find((world) => !world.is_default)?.id ?? COPY);
  const [choice, setChoice] = useState("");
  const target = choice || fallback;
  const [saved, setSaved] = useState<string | null>(null);

  const run = useMutation({
    mutationFn: async () => {
      let destination = target;
      if (destination === COPY) {
        destination = (await api<World>(`/api/v1/worlds/${worldId}/copy`, { method: "POST", body: JSON.stringify({ name: "" }) })).id;
      }
      await save(destination);
      return destination;
    },
    onSuccess: (destination) => {
      setSaved(destination);
      void queryClient.invalidateQueries({ queryKey: ["worlds", projectId] });
      for (const key of ["injections", "overrides", "mock-pages", "rule-activity"]) {
        void queryClient.invalidateQueries({ queryKey: [key, destination] });
      }
    },
  });

  if (saved) {
    return (
      <p className="rounded-lg border p-3" role="status">
        Saved. <Link className="link" to={`/projects/${projectId}/worlds/${saved}`}>Open the world</Link> to review the
        rules, or use it as the treatment world of an experiment.
      </p>
    );
  }
  return (
    <section aria-label="Save as rules" className="grid gap-2 rounded-lg border p-3">
      <p>{ready ? `This will create ${summary}.` : empty}</p>
      <div className="grid gap-1">
        <label className="text-[13px] font-medium" htmlFor="rule-target-world">Save into</label>
        <Select
          id="rule-target-world"
          block
          value={target}
          options={[
            { value: COPY, label: "A new copy of this answer's world" },
            ...list.map((world) => ({ value: world.id, label: `${world.name}${world.is_default ? " (default)" : ""}` })),
          ]}
          onChange={setChoice}
        />
      </div>
      {list.find((world) => world.id === target)?.is_default ? (
        <p className="muted text-xs">Rules in the default world apply to every later run that uses it.</p>
      ) : null}
      {run.error ? <p role="alert" className="danger">{run.error instanceof ApiError ? run.error.message : "Could not save the rules"}</p> : null}
      <div className="flex gap-2">
        <Button type="button" variant="default" disabled={!ready || run.isPending} onClick={() => run.mutate()}><Check aria-hidden />Save as rules</Button>
        <Button type="button" variant="secondary" onClick={onCancel}><X aria-hidden />Cancel</Button>
      </div>
    </section>
  );
}

function traceRow(row: { url: string; title: string; snippet: string; position?: number | null; origin?: TraceResult["origin"]; opened_later?: boolean; found_later?: boolean }): TraceResult {
  return {
    position: row.position ?? null,
    url: row.url,
    title: row.title,
    snippet: row.snippet,
    origin: row.origin ?? "sources",
    opened_later: row.opened_later ?? false,
    found_later: row.found_later ?? false,
  };
}

function OriginPills({ origin }: { origin: TraceResult["origin"] }) {
  const names = origin === "both" ? ["results", "sources"] as const : [origin];
  return names.map((name) => <span key={name} className={`origin-${name}`}>{name === "sources" ? "injected" : "search"}</span>);
}

function ResultList({ title, rows }: { title: string; rows: TraceResult[] }) {
  return (
    <section aria-label={title}>
      <h3 className="text-sm font-medium">{title}</h3>
      {rows.length ? (
        <ol className="mt-2 grid gap-3">
          {rows.map((row) => (
            <li key={`${row.position}-${row.url}`} className="grid gap-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="muted">{row.position ?? "–"}</span>
                <OriginPills origin={row.origin} />
                {row.opened_later ? <span className="step-chip">opened later</span> : null}
                {row.found_later ? <span className="step-chip">found later</span> : null}
              </div>
              {row.url ? (
                <a className="step-result-title" href={row.url} target="_blank" rel="noopener noreferrer">{row.title || row.url}</a>
              ) : <span>{row.title}</span>}
              {searchBrief(row.snippet) ? <p className="step-result-snippet">{searchBrief(row.snippet)}</p> : null}
            </li>
          ))}
        </ol>
      ) : <p className="muted mt-2">No rows.</p>}
    </section>
  );
}

function FindDetail({ step }: { step: TraceStep }) {
  return (
    <div className="mt-3 grid min-w-0 grid-cols-1 gap-2">
      <p className="break-words">Pattern: {step.pattern || "Not disclosed"}</p>
      {step.url ? <p className="break-all">{step.url}</p> : null}
      <ul className="grid min-w-0 gap-1 break-words">
        {(step.matches ?? []).map((match, index) => (
          <li key={`${match.line}-${index}`}>{match.line ? `${match.line}: ` : ""}{match.text}</li>
        ))}
      </ul>
      {step.matches?.length ? null : <p className="muted">No matches were disclosed.</p>}
    </div>
  );
}

// ─── Page step ────────────────────────────────────────────────────────────────

function PageDetail({ step, projectId, worldId }: { step: TraceStep; projectId?: string; worldId?: string }) {
  const [draft, setDraft] = useState<string | null>(null);
  const url = step.url ?? "";
  if (step.status === "failed") {
    return (
      <div className="mt-3 grid gap-2">
        {url ? <p className="break-all">{url}</p> : null}
        <p>The page could not be opened, so the model read nothing from it.</p>
      </div>
    );
  }
  if (step.text == null) {
    return (
      <div className="mt-3 grid gap-2">
        {url ? <p className="break-all">{url}</p> : null}
        <p className="muted">Opening…</p>
      </div>
    );
  }
  return (
    <div className="mt-3 grid min-w-0 grid-cols-1 gap-2">
      {url ? <p className="break-all">{url}</p> : null}
      {draft == null ? (
        <pre className="w-full min-w-0 whitespace-pre-wrap break-words rounded-lg border bg-[var(--surface)] p-3">{step.text}</pre>
      ) : (
        <CodeMirror value={draft} height="280px" extensions={[markdown()]} onChange={setDraft} aria-label="Page text" />
      )}
      {projectId && worldId && url ? (
        draft == null ? (
          <Tooltip content="Save an edited version as a mock page: runs in that world read your text for this URL and do not fetch the page.">
            <Button type="button" variant="outline" className="w-fit" onClick={() => setDraft(step.text ?? "")}><Pencil aria-hidden />Edit page text</Button>
          </Tooltip>
        ) : (
          <SaveRules
            projectId={projectId}
            worldId={worldId}
            summary="1 mock page for this URL"
            empty="Change the text to create a mock page."
            ready={draft.trim().length > 0 && draft !== step.text}
            onCancel={() => setDraft(null)}
            save={(target) => upsertByUrl(target, "mock-pages", "mock_pages", url, { content: draft })}
          />
        )
      ) : null}
    </div>
  );
}
