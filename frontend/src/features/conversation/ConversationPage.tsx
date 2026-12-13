import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, FolderRoot, GitBranch, Globe, PencilLine, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { api, ApiError, setCsrf } from "@/api/client";
import { Select } from "@/components/Select";
import { Dialog, DialogTitle } from "@/components/Dialog";
import { Tooltip } from "@/components/Tooltip";
import { AnswerMarks, AnswerText, type AnswerMark } from "@/features/conversation/AnswerText";
import { ObservationPanel } from "@/features/observe/ObservationPanel";
import type { RunObservation } from "@/features/observe/types";
import { Composer } from "@/features/conversation/Composer";
import { StepDetail } from "@/features/conversation/StepDetail";
import { Trace } from "@/features/conversation/Trace";
import {
  conversationDiff,
  displayConversationTitle,
  KindMark,
} from "@/features/conversation/ConversationsPage";
import {
  activityLabel,
  fetchTrace,
  followRun,
  isNearBottom,
  reduceRun,
  STATUS_LABEL,
  type RunView,
  type SseEvent,
  type TraceStep,
} from "@/features/conversation/stream";
import { Button } from "@/components/Button";
import { Badge } from "@/components/Badge";
import { AS_IT_IS, changeLabel, createChange, describeCounts, liveChanges, useChanges, useDefaultWorld } from "@/features/changes/changes";

// ─── Types ────────────────────────────────────────────────────────────────────

type Capabilities = {
  openai_configured: boolean;
  search_configured: boolean;
  models: string[];
  efforts: string[];
};

type Conversation = {
  id: string;
  title: string;
  model: string;
  effort: string;
  world_id?: string | null;
  run_status?: string | null;
  latest_run_id?: string | null;
  parent_conversation_id?: string | null;
  branch_message_id?: string | null;
  kind?: string;
  experiment_id?: string | null;
  question_id?: string | null;
  engine_target?: string | null;
};

type ConversationLink = {
  id: string;
  title: string;
  model?: string;
  effort?: string;
  parent_conversation_id?: string | null;
  branch_message_id?: string | null;
  run_status?: string | null;
  latest_run_id?: string | null;
};

type Message = {
  id: string;
  role: string;
  content: string;
  status: string;
  run_id: string | null;
  ordinal: number;
};

const ACTIVE = new Set(["queued", "running", "cancelling"]);

function draftKey(user: string, id: string) {
  return `draft:${user}:${id}`;
}

// ─── NewConversation ──────────────────────────────────────────────────────────

export function NewConversation() {
  const { projectId } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const me = useMe();
  const capQuery = useCapabilities();
  const capabilities = capQuery.data;
  const [model, setModel] = useState("");
  const [effort, setEffort] = useState("default");
  const [value, setValue] = useState("");
  const [error, setError] = useState("");
  // Asked on the web as it is unless a change is chosen: here, or by ?change= from a change's page.
  const [asked] = useSearchParams();
  const [changeId, setChangeId] = useState<string | null>(asked.get("change"));
  const [withChange, setWithChange] = useState(Boolean(asked.get("change")));
  const storageId = `new:${projectId ?? ""}`;
  const draftScope = useRef(storageId);

  // Set default model from capabilities
  useEffect(() => {
    if (capabilities?.models.length && !model) {
      setModel(capabilities.models[0]);
    }
  }, [capabilities, model]);

  const defaultWorld = useDefaultWorld(projectId);
  const changes = useChanges(projectId);
  const changeList = liveChanges(changes.data);
  const change = changeList.find((row) => row.id === changeId);

  // A new change opens on its own page, where what it does is added; that page links back here.
  const newChange = useMutation({
    mutationFn: () => {
      if (!defaultWorld.data) throw new Error("The project is still loading");
      return createChange(defaultWorld.data.id, "Untitled change");
    },
    onSuccess: (world) => {
      void queryClient.invalidateQueries({ queryKey: ["changes", projectId] });
      void queryClient.invalidateQueries({ queryKey: ["worlds", projectId] });
      navigate(`/projects/${projectId}/changes/${world.id}`);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not make a new change"),
  });

  // Restore draft from sessionStorage
  useEffect(() => {
    if (!me.data) return;
    const stored = sessionStorage.getItem(draftKey(me.data.username, storageId)) ?? "";
    setValue((current) => {
      if (draftScope.current !== storageId) {
        draftScope.current = storageId;
        return stored;
      }
      return current || stored;
    });
  }, [me.data, storageId]);

  function remember(next: string) {
    setValue(next);
    if (me.data) sessionStorage.setItem(draftKey(me.data.username, storageId), next);
  }

  const send = useMutation({
    mutationFn: async () => {
      const worldId = withChange ? changeId : defaultWorld.data?.id;
      if (!worldId) throw new Error("Choose a change first");
      const title = value.trim().slice(0, 80) || "New conversation";
      // 1. Create conversation
      const conv = await api<Conversation>(
        `/api/v1/projects/${projectId}/conversations`,
        {
          method: "POST",
          body: JSON.stringify({ world_id: worldId, title, model, effort }),
        },
      );
      // 2. Submit first message with Idempotency-Key
      const idempotencyKey = crypto.randomUUID();
      await api(`/api/v1/conversations/${conv.id}/messages`, {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        body: JSON.stringify({ content: value.trim(), origin: "user" }),
      });
      return conv.id;
    },
    onSuccess: (conversationId) => {
      if (me.data) sessionStorage.removeItem(draftKey(me.data.username, storageId));
      void queryClient.invalidateQueries({ queryKey: ["conversations", projectId] });
      navigate(`/projects/${projectId}/conversations/${conversationId}`);
    },
    onError: (err) =>
      setError(err instanceof ApiError ? err.message : "Could not send"),
  });

  return (
    <ConversationFrame
      title="New conversation"
      titleHeading={false}
      model={model}
      effort={effort}
      capabilities={capabilities}
      error={error}
    >
      <div className="mx-auto flex w-full max-w-[760px] flex-1 flex-col justify-end px-4 pb-6">
        <h1 className="mb-6 text-2xl font-medium leading-snug tracking-[-0.02em] text-balance">
          What would you like to investigate?
        </h1>
        <div className="mb-4 flex flex-wrap gap-2">
          <Field
            label="Model"
            value={model}
            options={capabilities?.models ?? (model ? [model] : [])}
            onChange={setModel}
          />
          <Field
            label="Effort"
            value={effort}
            options={capabilities?.efforts ?? [effort]}
            onChange={setEffort}
          />
          <div className="flex min-w-0 max-w-full flex-wrap items-center gap-2">
            <span className="text-[13px] leading-none">Ask on</span>
            <div className="segmented segmented-inline" role="group" aria-label="Which web to ask on">
              <button type="button" className="segment" aria-pressed={!withChange} onClick={() => setWithChange(false)}>
                <Globe aria-hidden size={14} />{AS_IT_IS}
              </button>
              <button type="button" className="segment" aria-pressed={withChange} onClick={() => setWithChange(true)}>
                <PencilLine aria-hidden size={14} />With a change
              </button>
            </div>
            {withChange ? (
              <>
                <label className="sr-only" htmlFor="setting-change">Change</label>
                <Select
                  id="setting-change"
                  className="min-w-0 max-w-[280px] shrink"
                  value={change ? change.id : ""}
                  placeholder="Choose a change"
                  options={[...changeList.map((row) => ({ value: row.id, label: changeLabel(row) })), { value: "__new__", label: "+ New change" }]}
                  onChange={(next) => (next === "__new__" ? newChange.mutate() : setChangeId(next))}
                />
                {change ? (
                  <Link to={`/projects/${projectId}/changes/${change.id}`} className="link text-[13px]">Edit this change</Link>
                ) : null}
              </>
            ) : null}
          </div>
        </div>
        <p className="muted mb-4 text-[13px]">
          {!withChange
            ? "The engine searches the real web and reads the real pages. Nothing is changed."
            : change
              ? `The engine will see the web with this change: ${describeCounts(change.counts).toLowerCase()}.`
              : "Choose the change the engine should see, or start a new one."}
        </p>
      </div>
      <div className="mx-auto w-full max-w-[800px]">
        <Composer
          value={value}
          onChange={remember}
          onSubmit={() => send.mutate()}
          disabled={!canAsk(capabilities) || send.isPending || !defaultWorld.data || (withChange && !change) || !model}
        />
      </div>
    </ConversationFrame>
  );
}

// ─── ConversationPage ─────────────────────────────────────────────────────────

export function ConversationPage() {
  const { projectId, conversationId = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const me = useMe();
  const defaultWorld = useDefaultWorld(projectId);
  const capabilities = useCapabilities().data;

  const conversation = useQuery({
    queryKey: ["conversation", conversationId],
    queryFn: () => api<Conversation>(`/api/v1/conversations/${conversationId}`),
    refetchInterval: (query) => {
      const status = query.state.data?.run_status ?? "";
      return ACTIVE.has(status) ? 2000 : false;
    },
  });

  const messages = useQuery({
    queryKey: ["messages", conversationId],
    queryFn: () => allMessages(conversationId),
    // Poll while a run is active so text content stays fresh even without SSE.
    refetchInterval: (query) => {
      const msgs = query.state.data?.messages ?? [];
      const hasActive = msgs.some((m) => m.status === "pending");
      return hasActive ? 2000 : false;
    },
  });

  const [events, setEvents] = useState<SseEvent[]>([]);
  const [value, setValue] = useState("");
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<{ runId: string; step: TraceStep } | null>(null);
  const returnFocus = useRef<HTMLElement | null>(null);

  const projectConversations = useQuery({
    queryKey: ["conversations", projectId],
    enabled: Boolean(projectId),
    queryFn: () =>
      api<{ conversations: ConversationLink[] }>(`/api/v1/projects/${projectId}/conversations`),
  });

  const [branchFrom, setBranchFrom] = useState<string | null>(null);
  const draftScope = useRef(conversationId);

  const runId =
    [...(messages.data?.messages ?? [])].reverse().find((m) => m.run_id)?.run_id ?? null;

  const [following, setFollowing] = useState(true);
  const logRef = useRef<HTMLDivElement>(null);
  const view = reduceRun(events);

  const assistant = [...(messages.data?.messages ?? [])].reverse().find(
    (m) => m.role === "assistant",
  );

  const storedStatus = conversation.data?.run_status ?? "";
  const storedTerminal = storedStatus !== "" && !ACTIVE.has(storedStatus);
  const running =
    !view.terminal &&
    !storedTerminal &&
    (assistant?.status === "pending" || (events.length > 0 && ACTIVE.has(view.status)));

  // SSE follow — only for active runs. Completed runs use the stored trace instead.
  useEffect(() => {
    if (!runId || storedTerminal) {
      setEvents([]);
      return;
    }
    const abort = new AbortController();
    void followRun(runId, setEvents, abort.signal).catch((err: unknown) => {
      if (err instanceof DOMException && err.name === "AbortError") return;
      setError(err instanceof Error ? err.message : "The event stream failed");
    });
    return () => abort.abort();
  }, [runId, storedTerminal]);

  // Once the live run settles, pull the stored content/status/trace immediately
  // instead of waiting for the next poll tick.
  useEffect(() => {
    if (!view.terminal) return;
    void queryClient.invalidateQueries({ queryKey: ["messages", conversationId] });
    void queryClient.invalidateQueries({ queryKey: ["conversation", conversationId] });
    void queryClient.invalidateQueries({ queryKey: ["conversations", projectId] });
    void queryClient.invalidateQueries({ queryKey: ["trace", runId] });
  }, [view.terminal, conversationId, projectId, runId, queryClient]);

  // Auto-scroll: while following, stay pinned to the bottom whenever the thread
  // grows — initial message load, stored trace arriving, live deltas, etc.
  useEffect(() => {
    const el = logRef.current;
    const thread = el?.firstElementChild;
    if (!el || !thread || !following) return;
    const pin = () => {
      el.scrollTop = el.scrollHeight;
    };
    pin();
    const observer = new ResizeObserver(pin);
    observer.observe(thread);
    return () => observer.disconnect();
  }, [following, conversationId]);

  // Reset to following when switching conversations.
  useEffect(() => {
    setFollowing(true);
  }, [conversationId]);

  // Restore draft
  useEffect(() => {
    if (!me.data) return;
    const stored = sessionStorage.getItem(draftKey(me.data.username, conversationId)) ?? "";
    setValue((current) => {
      if (draftScope.current !== conversationId) {
        draftScope.current = conversationId;
        return stored;
      }
      return current || stored;
    });
  }, [me.data, conversationId]);

  function remember(next: string) {
    setValue(next);
    if (me.data) sessionStorage.setItem(draftKey(me.data.username, conversationId), next);
  }

  const send = useMutation({
    mutationFn: async () => {
      const idempotencyKey = crypto.randomUUID();
      return api<{ run_id: string }>(`/api/v1/conversations/${conversationId}/messages`, {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        body: JSON.stringify({ content: value.trim(), origin: "user" }),
      });
    },
    onSuccess: () => {
      if (me.data) sessionStorage.removeItem(draftKey(me.data.username, conversationId));
      setValue("");
      setError("");
      setEvents([]);
      void queryClient.invalidateQueries({ queryKey: ["messages", conversationId] });
      void queryClient.invalidateQueries({ queryKey: ["conversation", conversationId] });
      void queryClient.invalidateQueries({ queryKey: ["conversations", projectId] });
    },
    onError: (err) => {
      setError(err instanceof ApiError ? err.message : "Could not send");
    },
  });

  const stop = useMutation({
    mutationFn: () =>
      api(`/api/v1/runs/${runId}/cancel`, { method: "POST" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["conversation", conversationId] });
    },
  });

  const branch = useMutation({
    mutationFn: async (body: {
      message_id: string;
      model: string;
      effort: string;
      draft: string;
    }) => {
      const created = await api<Conversation>(
        `/api/v1/conversations/${conversationId}/branches`,
        { method: "POST", body: JSON.stringify(body) },
      );
      return { id: created.id, draft: body.draft };
    },
    onSuccess: ({ id, draft }) => {
      setBranchFrom(null);
      // The server doesn't store drafts; seed the new conversation's composer locally.
      if (draft && me.data) sessionStorage.setItem(draftKey(me.data.username, id), draft);
      void queryClient.invalidateQueries({ queryKey: ["conversations", projectId] });
      navigate(`/projects/${projectId}/conversations/${id}`);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not branch"),
  });

  const conv = conversation.data;
  const allConversations = projectConversations.data?.conversations ?? [];
  // A conversation that holds one experiment run is a record: no follow-ups, no branches.
  const readOnly = conv?.kind === "system";

  // A live answer comes with what the engine searched, who it named and its raw response.
  const observedRun = conv?.engine_target && !running ? conv.latest_run_id : null;
  const observation = useQuery({
    queryKey: ["run-observation", observedRun],
    queryFn: () => api<RunObservation>(`/api/v1/runs/${observedRun}/observation`),
    enabled: Boolean(observedRun),
  });
  const marks = useMemo<AnswerMark[]>(
    () => (observation.data?.mentions ?? []).flatMap((mention) => mention.names.map((name) => ({ name, kind: mention.kind }))),
    [observation.data],
  );

  const mark: "root" | "branch" | undefined = conv?.parent_conversation_id
    ? "branch"
    : conv
      ? "root"
      : undefined;

  const stopping = stop.isPending || view.status === "cancelling" || conv?.run_status === "cancelling";
  const phase = stopping ? "Stopping" : activityLabel(view);
  const settledStatus = view.terminal || !storedTerminal ? "" : storedStatus;
  const announcement = view.terminal
    ? (STATUS_LABEL[view.status] ?? "Finished")
    : settledStatus
      ? (STATUS_LABEL[settledStatus] ?? "Finished")
      : "";

  function closeStep() {
    const node = returnFocus.current;
    setSelected(null);
    queueMicrotask(() => node?.focus());
  }

  return (
    <AnswerMarks.Provider value={marks}>
    <ConversationFrame
      title={conv?.title ?? "Conversation"}
      mark={mark}
      model={conv?.model ?? ""}
      effort={conv?.effort ?? ""}
      capabilities={capabilities}
      error={error}
      quiet={readOnly}
    >
      <div className="flex min-h-0 flex-1">
        <div className="flex min-w-0 flex-1 flex-col">
          <div className="sr-only" aria-live="polite">{announcement}</div>
          <div
            ref={logRef}
            role="region"
            tabIndex={0}
            aria-label="Conversation"
            className="relative min-h-0 flex-1 overflow-auto"
            onScroll={(e) => {
              const el = e.currentTarget;
              setFollowing(isNearBottom({ scrollTop: el.scrollTop, scrollHeight: el.scrollHeight, clientHeight: el.clientHeight }));
            }}
          >
            <div className="conversation-thread mx-auto grid w-full max-w-[800px] gap-8 px-4 py-8">
              {conv?.parent_conversation_id ? (
                <p className="text-sm">
                  <Link to={`/projects/${projectId}/conversations/${conv.parent_conversation_id}`}>
                    Parent conversation
                  </Link>
                </p>
              ) : null}
              {(messages.data?.messages ?? []).map((message) => (
                <MessageRow
                  key={message.id}
                  message={message}
                  conversationId={conversationId}
                  projectId={projectId}
                  latestRunId={runId}
                  liveView={view}
                  allConversations={allConversations}
                  running={running}
                  phase={phase}
                  selectedSeq={selected?.runId === message.run_id ? selected.step.seq : null}
                  onSelect={(step) => {
                    if (!message.run_id) return;
                    returnFocus.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
                    setSelected({ runId: message.run_id, step });
                  }}
                  onBranch={readOnly ? undefined : (messageId) => setBranchFrom(messageId)}
                />
              ))}
              {messages.isPending ? <p className="muted text-sm">Loading…</p> : null}
            </div>
            {observation.data ? <ObservationPanel observation={observation.data} /> : null}
            {conv?.world_id && !running && !conv.engine_target && defaultWorld.data ? (
              <p className="mx-auto w-full max-w-[800px] px-4 pb-4 text-sm">
                {conv.world_id === defaultWorld.data.id ? (
                  <span className="muted">Asked on the web as it is.</span>
                ) : (
                  <Link className="link" to={`/projects/${projectId}/changes/${conv.world_id}`}>See the change this answer saw</Link>
                )}
              </p>
            ) : null}
            {!following ? (
              <button
                type="button"
                className="jump-latest sticky bottom-4 left-1/2 z-10 -translate-x-1/2"
                onClick={() => {
                  setFollowing(true);
                  logRef.current?.scrollTo({ top: logRef.current.scrollHeight, behavior: "smooth" });
                }}
              >
                Jump to latest
              </button>
            ) : null}
          </div>

          {readOnly ? (
            <p className="mx-auto w-full max-w-[800px] px-4 pb-6 text-sm">
              {conv?.engine_target ? (
                <>
                  <Badge tone="success">Live</Badge>{" "}
                  This answer is one observation of a real AI engine ({conv.engine_target}).{" "}
                  {conv.question_id ? (
                    <Link to={`/projects/${projectId}/questions/${conv.question_id}`}>Back to the question</Link>
                  ) : null}
                </>
              ) : (
                <>
                  <Badge kind="simulated">Simulated</Badge>{" "}
                  This answer is one run of an experiment.{" "}
                  {conv?.experiment_id ? (
                    <Link to={`/projects/${projectId}/experiments/${conv.experiment_id}`}>Back to the experiment</Link>
                  ) : null}
                </>
              )}
            </p>
          ) : (
            <div className="mx-auto w-full max-w-[800px]">
              <Composer
                value={value}
                onChange={remember}
                onSubmit={() => send.mutate()}
                onStop={() => stop.mutate()}
                disabled={!canAsk(capabilities) || send.isPending || running}
                running={running}
                stopping={stopping}
              />
            </div>
          )}
        </div>

        {selected ? (
          <div className="step-pane flex min-h-0 flex-col overflow-hidden">
            <StepDetail
              step={selected.step}
              mode={conv?.engine_target ? "live" : "simulated"}
              projectId={projectId}
              worldId={conv?.engine_target ? null : conv?.world_id}
              onClose={closeStep}
            />
          </div>
        ) : null}
      </div>

      {branchFrom ? (
        <BranchDialog
          messageId={branchFrom}
          model={conv?.model ?? ""}
          effort={conv?.effort ?? ""}
          capabilities={capabilities}
          pending={branch.isPending}
          onClose={() => setBranchFrom(null)}
          onCreate={(body) => branch.mutate(body)}
        />
      ) : null}
    </ConversationFrame>
    </AnswerMarks.Provider>
  );
}

// ─── MessageRow ───────────────────────────────────────────────────────────────

type TurnProps = {
  message: Message;
  conversationId: string;
  projectId?: string;
  latestRunId: string | null;
  liveView: RunView;
  allConversations: ConversationLink[];
  running: boolean;
  phase: string;
  selectedSeq: number | null;
  onSelect: (step: TraceStep) => void;
  onBranch?: (messageId: string) => void;
};

function MessageRow(props: TurnProps) {
  const { message, onBranch } = props;
  if (message.role === "user") {
    return (
      <div className="grid justify-items-end gap-2">
        <p className="turn-user whitespace-pre-wrap">{message.content}</p>
        {onBranch ? (
          <Button type="button" variant="ghost" size="sm" onClick={() => onBranch(message.id)}><GitBranch aria-hidden />
            Branch
          </Button>
        ) : null}
      </div>
    );
  }

  return <AssistantMessage {...props} />;
}

// ─── AssistantMessage ─────────────────────────────────────────────────────────

function AssistantMessage({
  message,
  conversationId,
  projectId,
  latestRunId,
  liveView,
  allConversations,
  running,
  phase,
  selectedSeq,
  onSelect,
  onBranch,
}: TurnProps) {
  const isLatest = message.run_id === latestRunId;
  // For the latest in-flight run, use live SSE state; otherwise use a settled empty state.
  const live = isLatest
    ? liveView
    : { text: "", status: "", sources: [], steps: [], reasoning: [], terminal: true, request_id: "", error_category: "" };

  const isRunning = isLatest && running;
  const settledStatus = message.status !== "pending" ? message.status : "";

  // Fetch stored trace only once the run settles
  const stored = useQuery({
    queryKey: ["trace", message.run_id],
    enabled: Boolean(message.run_id) && !(isLatest && !live.terminal && !settledStatus),
    queryFn: () => fetchTrace(message.run_id ?? ""),
  });
  const trace: RunView | null =
    isLatest && !live.terminal && !settledStatus ? null : stored.data ?? null;

  const steps = trace?.steps ?? (isLatest ? live.steps : []);
  const status = settledStatus || trace?.status || (isLatest ? live.status : message.status);
  const requestId = trace?.request_id || (isLatest ? live.request_id : "");
  const errorCategory = trace?.error_category || (isLatest ? live.error_category : "");
  const sources = trace?.sources?.length ? trace.sources : isLatest ? live.sources : [];

  // Derive the displayed text: live delta while streaming, stored content once settled.
  const text = (isLatest ? live.text : "") || message.content;

  // Hide empty assistant placeholder while run hasn't produced any output yet.
  // (Prevents a flash of empty space before the first delta arrives.)
  if (!text && !(isLatest && (isRunning || live.terminal || live.steps.length))) {
    return null;
  }

  // Branches forked from this exact assistant message.
  const source = allConversations.find((c) => c.id === conversationId);
  const branches = allConversations.filter((c) => c.branch_message_id === message.id);

  function onCopy() {
    const content = text;
    if (content) void navigator.clipboard.writeText(content);
  }

  return (
    <article aria-label="Assistant answer" className="grid gap-3">
      <Trace
        steps={steps}
        selectedSeq={selectedSeq}
        onSelect={(seq) => {
          const step = steps.find((s) => s.seq === seq);
          if (step) onSelect(step);
        }}
      />
      {isLatest && live.reasoning.length ? (
        <details className="rounded-lg border px-3 py-2">
          <summary>Public reasoning summary</summary>
          {live.reasoning.map((item) => (
            <p key={item} className="mt-2 whitespace-pre-wrap text-sm">
              {item}
            </p>
          ))}
        </details>
      ) : isLatest && live.terminal ? (
        <p className="muted text-sm">Public reasoning summary: Not provided</p>
      ) : null}
      {text ? <AnswerText text={text} streaming={isRunning} sources={sources} /> : null}
      {isRunning ? (
        <p className="activity" role="status">
          <span className="activity-mark" aria-hidden="true">
            <span />
            <span />
            <span />
          </span>
          {phase}
        </p>
      ) : null}
      {status && status !== "completed" && status !== "pending" &&
      (isLatest ? live.terminal || Boolean(settledStatus) : true) ? (
        <p className="notice">
          {STATUS_LABEL[status] ?? status}
          {errorCategory ? ` · ${errorCategory}` : ""}
          {requestId ? ` · ${requestId}` : ""}. Partial results above are kept.
          {message.run_id ? (
            <> <a href={`/api/v1/runs/${message.run_id}/trace?raw=1`}>Download raw trace</a></>
          ) : null}
        </p>
      ) : null}
      {branches.length ? (
        <div className="grid gap-1">
          <p className="text-sm font-medium">Branches from here</p>
          <ul className="grid gap-1">
            {branches.map((item) => {
              const diff = source ? conversationDiff(source, item) : "";
              return (
                <li key={item.id}>
                  <div className="flex items-center gap-1">
                    <Link
                      className="nav-row flex min-w-0 flex-1 items-center gap-2"
                      to={`/projects/${projectId}/conversations/${item.id}`}
                    >
                      <KindMark branched status={item.run_status} />
                      <span className="min-w-0 flex-1 truncate">
                        {displayConversationTitle(item.title, item.parent_conversation_id)}
                      </span>
                    </Link>
                  </div>
                  {diff ? (
                    <p className="px-3 pb-1 text-xs text-[var(--muted)]">{diff}</p>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}
      {!isRunning ? (
        <div className="flex gap-2">
          <Button type="button" variant="ghost" size="sm" onClick={onCopy}><Copy aria-hidden />
            Copy
          </Button>
          {message.status !== "pending" && onBranch ? (
            <Button type="button" variant="ghost" size="sm" onClick={() => onBranch(message.id)}><GitBranch aria-hidden />
              Branch
            </Button>
          ) : null}
        </div>
      ) : null}
    </article>
  );
}

// ─── BranchDialog ─────────────────────────────────────────────────────────────

function BranchDialog({
  messageId,
  model,
  effort,
  capabilities,
  pending,
  onClose,
  onCreate,
}: {
  messageId: string;
  model: string;
  effort: string;
  capabilities?: Capabilities;
  pending: boolean;
  onClose: () => void;
  onCreate: (body: { message_id: string; model: string; effort: string; draft: string }) => void;
}) {
  const [nextModel, setNextModel] = useState(model);
  const [nextEffort, setNextEffort] = useState(effort);
  const [draft, setDraft] = useState("");

  return (
    <Dialog open onClose={onClose} labelledBy="branch-title" className="max-w-[480px] p-6">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onCreate({ message_id: messageId, model: nextModel, effort: nextEffort, draft });
        }}
      >
        <DialogTitle id="branch-title" className="text-xl font-medium tracking-[-0.02em]">
          Branch
        </DialogTitle>
        <p className="muted mt-2 text-sm">
          This copies the conversation up to the selected message and does not send a question.
        </p>
        <div className="mt-4 flex flex-wrap gap-2">
          <Field
            label="Model"
            value={nextModel}
            options={capabilities?.models ?? [nextModel]}
            onChange={setNextModel}
          />
          <Field
            label="Effort"
            value={nextEffort}
            options={capabilities?.efforts ?? [nextEffort]}
            onChange={setNextEffort}
          />
        </div>
        <label className="mt-4 block text-[13px]" htmlFor="branch-draft">
          Draft follow-up
          <textarea
            id="branch-draft"
            className="mt-1 min-h-20 w-full rounded-lg border p-3"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
          />
        </label>
        <div className="mt-4 flex justify-end gap-2">
          <Button type="button" variant="outline" onClick={onClose}><X aria-hidden />
            Cancel
          </Button>
          <Button type="submit" variant="default" disabled={pending}><GitBranch aria-hidden />
            Create branch
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

// ─── ConversationFrame ────────────────────────────────────────────────────────

function ConversationFrame({
  title,
  titleHeading = true,
  mark,
  model,
  effort,
  capabilities,
  error,
  quiet = false,
  children,
}: {
  title: string;
  titleHeading?: boolean;
  mark?: "root" | "branch";
  model: string;
  effort: string;
  capabilities?: Capabilities;
  error: string;
  quiet?: boolean;        // a read-only record: no warnings about asking
  children: ReactNode;
}) {
  const missing = !quiet && capabilities && !canAsk(capabilities);
  const noSearch = !quiet && capabilities && canAsk(capabilities) && !capabilities.search_configured;
  return (
    <section className="flex min-h-0 flex-1 flex-col bg-[var(--surface)]">
      <header className="flex h-12 items-center gap-2 border-b border-[var(--line)] bg-[var(--surface)] px-4">
        {titleHeading ? (
          <h1 className="flex min-w-0 flex-1 items-center gap-2 truncate text-sm font-medium">
            <TitleMark mark={mark} />
            <span className="min-w-0 truncate">{title}</span>
          </h1>
        ) : (
          <p className="min-w-0 flex-1 truncate text-sm font-medium">{title}</p>
        )}
        <span className="hidden text-xs text-[var(--muted)] sm:inline">
          {model}
          {effort ? ` · ${effort}` : ""}
        </span>
      </header>
      {missing ? (
        <p role="alert" className="notice">
          Add OPENAI_API_KEY on the server before asking a question. This screen will not invent an answer.
        </p>
      ) : null}
      {noSearch ? (
        <p className="muted border-b px-4 py-2 text-sm">
          Web search is not set up on the server. The model will answer without searching.
        </p>
      ) : null}
      {error ? (
        <p role="alert" className="danger px-4 py-2 text-sm">
          {error}
        </p>
      ) : null}
      {children}
    </section>
  );
}

function TitleMark({ mark }: { mark?: "root" | "branch" }) {
  if (!mark) return null;
  const Icon = mark === "branch" ? GitBranch : FolderRoot;
  const label = mark === "branch" ? "Branch" : "Root";
  return (
    <Tooltip content={label}>
      <span className="kind-mark">
        <Icon aria-hidden size={15} strokeWidth={2} />
        <span className="sr-only">{label}</span>
      </span>
    </Tooltip>
  );
}

// ─── Shared helpers ────────────────────────────────────────────────────────────

function Field({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: string[];
  onChange: (value: string) => void;
}) {
  const id = `setting-${label.toLowerCase()}`;
  return (
    <label className="inline-flex items-center gap-2 text-[13px] leading-none" htmlFor={id}>
      {label}
      <Select
        id={id}
        value={value}
        options={options.map((option) => ({ value: option, label: option }))}
        onChange={onChange}
      />
    </label>
  );
}

/** Every message of a conversation: the API pages them, 100 at a time. */
async function allMessages(conversationId: string) {
  const messages: Message[] = [];
  let cursor: number | null = 0;
  while (cursor !== null) {
    const page: { messages: Message[]; next_cursor: number | null } = await api(
      `/api/v1/conversations/${conversationId}/messages?after=${cursor}&limit=100`,
    );
    messages.push(...page.messages);
    cursor = page.next_cursor;
  }
  return { messages };
}

function canAsk(capabilities?: Capabilities) {
  return Boolean(capabilities?.openai_configured);
}

function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      const me = await api<{ username: string; csrf_token: string }>("/api/v1/auth/me");
      setCsrf(me.csrf_token);
      return me;
    },
  });
}

function useCapabilities() {
  return useQuery({
    queryKey: ["capabilities"],
    queryFn: () => api<Capabilities>("/api/v1/capabilities"),
  });
}
