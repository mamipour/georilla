import { markdown } from "@codemirror/lang-markdown";
import CodeMirror from "@uiw/react-codemirror";
import { useEffect, useRef, useState } from "react";
import { api } from "@/api/client";
import { SearchResultEditor } from "@/features/conversation/searchEdits";
import { searchBrief, searchOperations } from "@/features/conversation/searchOperations";
import type { OverrideRow, TraceResult, TraceStep } from "@/features/conversation/stream";

export type SearchRule = { query: string; operations: Record<string, unknown>[] };
export type PageOverride = { snapshot_id: string };

export function StepDetail({
  step,
  mode,
  runId,
  projectId,
  override,
  onClose,
  onStageSearch,
  onStagePage,
}: {
  step: TraceStep;
  mode?: string;
  runId?: string;
  projectId?: string;
  override?: OverrideRow | null;
  onClose: () => void;
  onStageSearch?: (rule: SearchRule) => void;
  onStagePage?: (page: PageOverride) => void;
}) {
  const exposure = step.exposure === "disclosed_after" ? "Disclosed after" : "Delivered to model";
  const editable = Boolean(onStageSearch || onStagePage);
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    closeRef.current?.focus();
  }, [step.seq]);
  useEffect(() => {
    function onKey(event: globalThis.KeyboardEvent) {
      if (event.key !== "Escape") return;
      const target = event.target;
      if (target instanceof Element && target.closest(".row-actions")) return;
      onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <aside className="flex min-h-0 w-full min-w-0 flex-1 flex-col overflow-hidden bg-[var(--surface)] shadow-[-12px_0_40px_rgba(20,24,31,0.06)] max-md:fixed max-md:inset-0 max-md:z-20" aria-label="Step detail">
      <div className="flex h-14 items-center justify-between border-b border-black/5 px-4">
        <h2 className="text-sm font-medium tracking-[-0.02em]">Step {step.seq}</h2>
        <button ref={closeRef} type="button" className="btn" onClick={onClose}>Close</button>
      </div>
      <div className="step-scroll min-h-0 min-w-0 flex-1 px-4 py-4 text-sm">
        <p className="muted">{exposure}{mode ? ` · ${mode}` : ""}{step.status !== "delivered" && step.status !== "disclosed" ? ` · ${step.status}` : ""}</p>
        {mode === "native" && editable ? <p className="mt-2">Edits on a native run become an instrumented branch. The provider did not expose this text to the model.</p> : null}
        {step.kind === "search" && override ? <OverrideAudit override={override} /> : null}
        {step.kind === "search" ? <SearchDetail key={step.seq} step={step} onStageSearch={onStageSearch} /> : null}
        {step.kind === "find" ? <FindDetail step={step} /> : null}
        {step.kind === "open" || step.kind === "read" ? (
          <PageDetail step={step} runId={runId} projectId={projectId} onStagePage={onStagePage} />
        ) : null}
      </div>
    </aside>
  );
}

function OverrideAudit({ override }: { override: OverrideRow }) {
  if (!override.configured.length) return null;
  const configuredQueries = override.configured.map((rule) => rule.query ?? "").filter(Boolean);
  if (!override.matched) {
    return (
      <section aria-label="Override audit" className="notice mt-3 grid gap-1">
        <p className="font-medium">No rule matched this query.</p>
        <p>The model searched for [{override.query}]. Matching uses the exact query string.</p>
        <p>Configured for: {configuredQueries.map((query) => `[${query}]`).join(", ")}</p>
      </section>
    );
  }
  return (
    <section aria-label="Override audit" className="mt-3 grid gap-1 rounded-lg border p-3">
      <p className="font-medium">Rule applied</p>
      <ul className="grid gap-1">
        {override.applied.map((item, index) => (
          <li key={`${item.rule_id}-${item.operation}-${index}`}>{item.op}{item.label ? ` · ${item.label}` : ""}</li>
        ))}
      </ul>
      {override.dropped.length ? <p className="muted">Dropped by the list cap: {override.dropped.map((row) => row.title || row.url).join(", ")}</p> : null}
      {override.removed.length ? <p className="muted">Removed: {override.removed.map((row) => row.title || row.url).join(", ")}</p> : null}
    </section>
  );
}

function SearchDetail({ step, onStageSearch }: { step: TraceStep; onStageSearch?: (rule: SearchRule) => void }) {
  const queries = step.queries?.filter(Boolean) ?? [];
  const [rows, setRows] = useState<TraceResult[]>(step.results ?? []);
  const stage = useRef(onStageSearch);
  stage.current = onStageSearch;
  useEffect(() => {
    stage.current?.({
      query: step.query || step.queries?.find(Boolean) || "",
      operations: searchOperations(step.results ?? [], rows),
    });
  }, [rows, step]);
  return (
    <div className="mt-3 grid min-w-0 grid-cols-1 gap-4">
      {queries.length ? (
        <p>Queries: {queries.join(" · ")}</p>
      ) : null}
      {onStageSearch ? <SearchResultEditor rows={rows} onChange={(next) => setRows(next.map(traceRow))} /> : <ResultList title="Delivered" rows={step.results ?? []} />}
      {step.original?.length ? <ResultList title="Original" rows={step.original} /> : null}
    </div>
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
  return names.map((name) => <span key={name} className={`origin-${name}`}>{name}</span>);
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

function PageDetail({
  step,
  runId,
  projectId,
  onStagePage,
}: {
  step: TraceStep;
  runId?: string;
  projectId?: string;
  onStagePage?: (page: PageOverride) => void;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const [originalId, setOriginalId] = useState("");
  const [error, setError] = useState("");
  if ((step.exposure === "disclosed_after" || step.text == null) && draft == null) {
    return (
      <div className="mt-3 grid gap-2">
        <p>Not exposed by the provider. The open is disclosed, but the page text is not.</p>
        {onStagePage && runId && step.url ? (
          <button type="button" className="btn w-fit" onClick={() => void loadPage(runId, step.url ?? "", setDraft, setOriginalId, setError)}>Edit page text</button>
        ) : null}
        {error ? <p className="danger">{error}</p> : null}
      </div>
    );
  }
  return (
    <div className="mt-3 grid min-w-0 grid-cols-1 gap-2">
      {step.url ? <p className="break-all">{step.url}</p> : null}
      {step.contains_changed_passage ? <p className="step-chip w-fit">Changed passage in this window</p> : null}
      {draft == null ? <pre className="w-full min-w-0 whitespace-pre-wrap break-words rounded-lg border bg-[var(--surface)] p-3">{step.text}</pre> : (
        <CodeMirror value={draft} height="240px" extensions={[markdown()]} onChange={setDraft} aria-label="Page text" />
      )}
      {onStagePage && runId && step.url ? (
        <button type="button" className="btn w-fit" onClick={() => {
          if (draft == null) void loadPage(runId, step.url ?? "", setDraft, setOriginalId, setError);
          else void saveTreatment(projectId, step.url ?? "", originalId, draft, onStagePage, setError);
        }}>{draft == null ? "Edit page text" : "Stage page edit"}</button>
      ) : null}
      {error ? <p className="danger">{error}</p> : null}
    </div>
  );
}

async function loadPage(
  runId: string,
  url: string,
  setDraft: (value: string) => void,
  setOriginalId: (value: string) => void,
  setError: (value: string) => void,
) {
  try {
    const snapshot = await api<{ id: string; text: string }>(`/api/v1/runs/${runId}/page-snapshots`, {
      method: "POST",
      body: JSON.stringify({ url }),
    });
    setOriginalId(snapshot.id);
    setDraft(snapshot.text);
    setError("");
  } catch (err) {
    setError(err instanceof Error ? err.message : "Could not load the captured page");
  }
}

async function saveTreatment(
  projectId: string | undefined,
  url: string,
  originalId: string,
  text: string,
  onStagePage: (page: PageOverride) => void,
  setError: (value: string) => void,
) {
  if (!projectId || !originalId) return;
  try {
    const treatment = await api<{ id: string }>(`/api/v1/projects/${projectId}/snapshots`, {
      method: "POST",
      body: JSON.stringify({ requested_url: url, text, provenance: "treatment", original_snapshot_id: originalId }),
    });
    onStagePage({ snapshot_id: treatment.id });
    setError("");
  } catch (err) {
    setError(err instanceof Error ? err.message : "Could not save the page edit");
  }
}
