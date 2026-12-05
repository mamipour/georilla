export type SseEvent = {
  id: number;
  type: string;
  data: { data?: Record<string, unknown> };
};

const TERMINAL = new Set(["run.completed", "run.incomplete", "run.failed", "run.cancelled", "run.refused", "run.interrupted"]);

export function isNearBottom(metrics: { scrollTop: number; scrollHeight: number; clientHeight: number }) {
  return metrics.scrollHeight - metrics.scrollTop - metrics.clientHeight < 80;
}

export function parseSseChunk(buffer: string): { events: SseEvent[]; rest: string } {
  const parts = buffer.split("\n\n");
  const rest = parts.pop() ?? "";
  const events: SseEvent[] = [];
  for (const part of parts) {
    const event = parseBlock(part);
    if (event) events.push(event);
  }
  return { events, rest };
}

function parseBlock(block: string): SseEvent | null {
  let id = "";
  let type = "";
  const data: string[] = [];
  for (const line of block.split("\n")) {
    if (line.startsWith(":") || line === "") continue;
    if (line.startsWith("id: ")) id = line.slice(4).trim();
    else if (line.startsWith("event: ")) type = line.slice(7).trim();
    else if (line.startsWith("data: ")) data.push(line.slice(6));
  }
  if (!type) return null;
  let parsed: SseEvent["data"] = {};
  if (data.length) parsed = JSON.parse(data.join("\n")) as SseEvent["data"];
  return { id: Number(id), type, data: parsed };
}

export type TraceOrigin = "results" | "sources" | "both";

export type TraceResult = {
  position: number | null;
  url: string;
  title: string;
  snippet: string;
  origin: TraceOrigin;
  opened_later: boolean;
  found_later: boolean;
};

export type TraceStep = {
  seq: number;
  kind: "search" | "open" | "read" | "find";
  provider_call_id: string;
  call_id: string;
  status: "delivered" | "failed" | "fixture_miss" | "disclosed";
  exposure: "delivered_to_model" | "disclosed_after";
  search_id?: string | number;
  query?: string;
  queries?: string[];
  result_count?: number;
  source_count?: number;
  modified?: boolean;
  results?: TraceResult[];
  original?: TraceResult[] | null;
  url?: string;
  page_id?: string | null;
  start_line?: number | null;
  text?: string | null;
  pattern?: string | null;
  matches?: { line?: number; text?: string }[] | null;
  overlap?: string | null;
  contains_changed_passage?: boolean;
};

export type TraceCounts = { searches: number; opens: number; finds: number; reads: number; modified: number };

export type TraceView = {
  run_id: string;
  mode: string;
  status: string;
  error_category: string | null;
  request_id: string;
  counts: TraceCounts;
  steps: TraceStep[];
};

export type RunSource = { id: number; url: string; title?: string };

export type RunView = {
  text: string;
  status: string;
  sources: RunSource[];
  steps: TraceStep[];
  reasoning: string[];
  terminal: boolean;
  request_id: string;
  error_category: string;
};

export function reduceRun(events: SseEvent[]): RunView {
  const seen = new Set<number>();
  let deltas = "";
  let terminalText: string | null = null;
  let status = "queued";
  let terminal = false;
  let requestId = "";
  let errorCategory = "";
  let sources: RunSource[] = [];
  const steps: TraceStep[] = [];
  const reasoning: string[] = [];
  for (const event of events) {
    if (seen.has(event.id)) continue;
    seen.add(event.id);
    const data = event.data.data ?? {};
    if (event.type === "answer.delta") deltas += String(data.text ?? "");
    if (event.type === "search.started") {
      steps.push(blankStep(steps.length + 1, "search", data, {
        query: String(data.query ?? ""),
        queries: [String(data.query ?? "")],
        results: [],
        modified: false,
      }));
    }
    if (event.type === "search.completed") {
      const results = traceResults(data.results);
      const target = openSearch(steps, data) ?? steps[steps.push(blankStep(steps.length + 1, "search", data, {})) - 1];
      target.query = String(data.query ?? target.query ?? "");
      target.queries = stringList(data.queries) ?? (target.query ? [target.query] : []);
      target.search_id = (data.search_id ?? data.search_action_id ?? target.search_id) as string | number | undefined;
      target.modified = Boolean(data.modified);
      target.results = results;
      target.result_count = typeof data.result_count === "number" ? data.result_count : results.length;
      target.source_count = typeof data.source_count === "number" ? data.source_count : results.length;
      target.original = data.modified ? traceResults(data.original) : null;
      if (data.action_type) target.exposure = "disclosed_after";
    }
    if (event.type === "page.started") {
      const kind = data.action_type === "find_in_page" ? "find" : "open";
      steps.push(blankStep(steps.length + 1, kind, data, {
        url: String(data.url ?? ""),
        pattern: typeof data.pattern === "string" ? data.pattern : null,
        exposure: data.action_type ? "disclosed_after" : "delivered_to_model",
        status: data.action_type ? "disclosed" : "delivered",
      }));
    }
    if (event.type === "page.completed") {
      const kind = data.kind === "read" ? "read" : "open";
      const callId = typeof data.call_id === "string" ? data.call_id : "";
      const target = kind === "open"
        ? (steps.find((item) => item.kind === "open" && callId && item.call_id === callId) ?? lastKind(steps, "open"))
        : null;
      const step = target ?? steps[steps.push(blankStep(steps.length + 1, kind, data, {})) - 1];
      step.kind = kind;
      step.url = String(data.url ?? step.url ?? "");
      step.page_id = (data.page_id as string | null | undefined) ?? step.page_id ?? null;
      step.start_line = typeof data.start_line === "number" ? data.start_line : step.start_line ?? null;
      step.text = typeof data.text === "string" ? data.text : step.text ?? null;
    }
    if (event.type === "find.completed") {
      const target = lastKind(steps, "find") ?? steps[steps.push(blankStep(steps.length + 1, "find", data, {})) - 1];
      target.url = String(data.url ?? target.url ?? "");
      target.page_id = (data.page_id as string | null | undefined) ?? null;
      target.pattern = typeof data.pattern === "string" ? data.pattern : target.pattern ?? null;
      target.matches = Array.isArray(data.matches) ? data.matches as TraceStep["matches"] : [];
    }
    if (event.type === "tool.failed") {
      const callId = typeof data.call_id === "string" ? data.call_id : "";
      const last = steps.find((step) => callId && step.call_id === callId) ?? steps[steps.length - 1];
      if (last) last.status = data.error && typeof data.error === "object" && (data.error as { error?: string }).error === "fixture_miss" ? "fixture_miss" : "failed";
    }
    if (event.type === "reasoning_summary.available" && data.text) reasoning.push(String(data.text));
    if (event.type === "run.started") status = "running";
    if (TERMINAL.has(event.type)) {
      terminal = true;
      status = String(data.status ?? event.type.slice("run.".length));
      if (typeof data.text === "string" && data.text) terminalText = data.text;
      if (typeof data.request_id === "string") requestId = data.request_id;
      if (typeof data.error_type === "string") errorCategory = data.error_type;
      if (Array.isArray(data.sources)) sources = data.sources as RunSource[];
    }
  }
  markLater(steps);
  return { text: terminalText ?? deltas, status, sources, steps, reasoning, terminal, request_id: requestId, error_category: errorCategory };
}

function blankStep(seq: number, kind: TraceStep["kind"], data: Record<string, unknown>, extra: Partial<TraceStep>): TraceStep {
  return {
    seq,
    kind,
    provider_call_id: String(data.call_id ?? data.search_action_id ?? ""),
    call_id: String(data.call_id ?? ""),
    status: "delivered",
    exposure: "delivered_to_model",
    ...extra,
  };
}

function openSearch(steps: TraceStep[], data: Record<string, unknown>) {
  const callId = typeof data.call_id === "string" ? data.call_id : "";
  for (let index = steps.length - 1; index >= 0; index -= 1) {
    const step = steps[index];
    if (step.kind !== "search") continue;
    if (!callId || step.call_id === callId || !step.results?.length) return step;
  }
  return undefined;
}

function lastKind(steps: TraceStep[], kind: TraceStep["kind"]) {
  for (let index = steps.length - 1; index >= 0; index -= 1) {
    if (steps[index].kind === kind) return steps[index];
  }
  return undefined;
}

function stringList(value: unknown) {
  if (!Array.isArray(value)) return undefined;
  return value.filter((item): item is string => typeof item === "string");
}

function traceResults(value: unknown): TraceResult[] {
  if (!Array.isArray(value)) return [];
  const rows: TraceResult[] = [];
  value.forEach((row, index) => {
    if (!row || typeof row !== "object") return;
    const record = row as Record<string, unknown>;
    const url = typeof record.url === "string" ? record.url : "";
    const title = typeof record.title === "string" ? record.title : "";
    if (!url && !title) return;
    const origin = record.origin === "results" || record.origin === "both" || record.origin === "sources" ? record.origin : "sources";
    rows.push({
      position: typeof record.position === "number" ? record.position : index + 1,
      url,
      title,
      snippet: typeof record.snippet === "string" ? record.snippet : "",
      origin,
      opened_later: Boolean(record.opened_later),
      found_later: Boolean(record.found_later),
    });
  });
  return rows;
}

function markLater(steps: TraceStep[]) {
  const opened = new Set<string>();
  const found = new Set<string>();
  for (let index = steps.length - 1; index >= 0; index -= 1) {
    const step = steps[index];
    if (step.kind === "search") {
      for (const row of step.results ?? []) {
        row.opened_later = row.opened_later || opened.has(row.url);
        row.found_later = row.found_later || found.has(row.url);
      }
    } else if (step.url && step.kind === "open") opened.add(step.url);
    else if (step.url && step.kind === "find") found.add(step.url);
  }
}

export function traceCounts(steps: TraceStep[]): TraceCounts {
  return {
    searches: steps.filter((step) => step.kind === "search").length,
    opens: steps.filter((step) => step.kind === "open").length,
    finds: steps.filter((step) => step.kind === "find").length,
    reads: steps.filter((step) => step.kind === "read").length,
    modified: steps.filter((step) => step.modified).length,
  };
}

export type OverrideRow = {
  id: string;
  override_id: string;
  match_status: string;
  reason: string;
  query: string;
  configured: { id?: string; query?: string; operations?: { op?: string }[] }[];
  matched: boolean;
  applied: { rule_id?: string; operation?: number; op?: string; label?: string }[];
  delivered: { url?: string; title?: string }[];
  dropped: { url?: string; title?: string; reason?: string }[];
  removed: { url?: string; title?: string }[];
  note: string;
};

export async function fetchOverrides(runId: string): Promise<OverrideRow[]> {
  const response = await fetch(`/api/v1/runs/${runId}/overrides`, { credentials: "include", cache: "no-store" });
  if (!response.ok) throw new Error("Could not load the override audit");
  const body = await response.json() as { overrides?: OverrideRow[] };
  return body.overrides ?? [];
}

/** The audit row for a search step, matched on the exact query the model issued. */
export function overrideForStep(step: Pick<TraceStep, "kind" | "query">, overrides: OverrideRow[] | undefined): OverrideRow | null {
  if (step.kind !== "search" || !overrides?.length) return null;
  return overrides.find((row) => row.query === (step.query ?? "")) ?? null;
}

export async function fetchTrace(runId: string): Promise<RunView> {
  const response = await fetch(`/api/v1/runs/${runId}/trace`, { credentials: "include", cache: "no-store" });
  if (!response.ok) throw new Error("Could not load the trace");
  const body = await response.json() as { events?: SseEvent[]; status?: string; error_category?: string | null };
  // Re-use reduceRun so stored traces and live views are always identical.
  const view = reduceRun(body.events ?? []);
  // Prefer the settled status stored on the run over the derived status from events.
  if (body.status) view.status = body.status;
  if (body.error_category) view.error_category = body.error_category;
  return view;
}

export function activityLabel(view: Pick<RunView, "status" | "steps" | "text">): string {
  if (view.status === "cancelling") return "Stopping";
  if (view.text) return "Writing";
  const last = view.steps[view.steps.length - 1];
  if (!last) return view.status === "queued" ? "Queued" : "Working";
  if (last.kind === "search") return "Searching";
  if (last.kind === "find") return "Searching the page";
  return "Reading";
}

export const STATUS_LABEL: Record<string, string> = {
  queued: "Queued",
  running: "Running",
  cancelling: "Stopping",
  completed: "Completed",
  incomplete: "Incomplete",
  refused: "Refused",
  round_budget_exhausted: "Round budget reached",
  tool_budget_exhausted: "Tool budget reached",
  cancelled: "Cancelled",
  interrupted: "Interrupted",
  failed: "Failed",
};

export async function followRun(runId: string, onChange: (events: SseEvent[]) => void, signal: AbortSignal) {
  const events: SseEvent[] = [];
  let cursor = 0;
  while (!signal.aborted) {
    const response = await fetch(`/api/v1/runs/${runId}/events?after=${cursor}`, { credentials: "include", signal, cache: "no-store" });
    if (!response.ok || !response.body) throw new Error("The event stream failed");
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let rest = "";
    let terminal = false;
    while (!signal.aborted) {
      const chunk = await reader.read();
      if (chunk.done) break;
      const parsed = parseSseChunk(rest + decoder.decode(chunk.value, { stream: true }));
      rest = parsed.rest;
      if (!parsed.events.length) continue;
      events.push(...parsed.events);
      cursor = parsed.events[parsed.events.length - 1].id;
      onChange(events.slice());
      if (reduceRun(events).terminal) terminal = true;
    }
    if (terminal || signal.aborted) return;
    await wait(250, signal);
  }
}

function wait(ms: number, signal: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener("abort", () => {
      clearTimeout(timer);
      reject(new DOMException("Aborted", "AbortError"));
    }, { once: true });
  });
}
