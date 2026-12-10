import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FolderRoot, GitBranch, MessageSquare, Square } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { api, ApiError } from "@/api/client";
import { PageHeading } from "@/components/sections";
import { Button, buttonVariants } from "@/components/Button";
import { cn } from "@/lib/utils";
import { Tooltip } from "@/components/Tooltip";

type Conversation = {
  id: string;
  title: string;
  mode?: string;
  model?: string;
  effort?: string;
  run_status?: string | null;
  latest_run_id?: string | null;
  experiment_version_id?: string | null;
  parent_conversation_id?: string | null;
};

const WORKING = new Set(["queued", "running"]);
const FAILED = new Set(["failed", "refused", "incomplete", "round_budget_exhausted", "tool_budget_exhausted"]);
const BRANCH_PREFIX = "Branch of ";

export function displayConversationTitle(title: string, parentId?: string | null) {
  if (!parentId || !title.startsWith(BRANCH_PREFIX)) return title;
  return title.slice(BRANCH_PREFIX.length).trim() || title;
}

function runMark(status?: string | null) {
  if (status === "cancelling" || (status && WORKING.has(status))) {
    return { label: status === "cancelling" ? "Stopping" : "Working", className: "run-mark-working" };
  }
  if (status === "completed") return { label: "Done", className: "run-mark-done" };
  if (status === "cancelled") return { label: "Cancelled", className: "" };
  if (status === "interrupted") return { label: "Interrupted", className: "run-mark-failed" };
  if (status && FAILED.has(status)) return { label: "Failed", className: "run-mark-failed" };
  return null;
}

export function buildConversationTree(conversations: Conversation[]) {
  const ids = new Set(conversations.map((conversation) => conversation.id));
  const byParent = new Map<string | null, Conversation[]>();
  for (const conversation of conversations) {
    const parent = conversation.parent_conversation_id && ids.has(conversation.parent_conversation_id)
      ? conversation.parent_conversation_id
      : null;
    const list = byParent.get(parent) ?? [];
    list.push(conversation);
    byParent.set(parent, list);
  }
  const nodes: { conversation: Conversation; depth: number; diff: string }[] = [];
  const walk = (parent: string | null, depth: number) => {
    for (const conversation of byParent.get(parent) ?? []) {
      const source = conversations.find((item) => item.id === conversation.parent_conversation_id);
      nodes.push({ conversation, depth, diff: source ? conversationDiff(source, conversation) : "" });
      walk(conversation.id, depth + 1);
    }
  };
  walk(null, 0);
  return nodes;
}

export function conversationDiff(parent: Pick<Conversation, "mode" | "model" | "effort" | "experiment_version_id">, child: Pick<Conversation, "mode" | "model" | "effort" | "experiment_version_id">) {
  const parts: string[] = [];
  if (parent.mode && child.mode && parent.mode !== child.mode) parts.push(child.mode);
  if (parent.model && child.model && parent.model !== child.model) parts.push(child.model);
  if (parent.effort && child.effort && parent.effort !== child.effort) parts.push(child.effort);
  if ((parent.experiment_version_id ?? null) !== (child.experiment_version_id ?? null) && child.experiment_version_id) parts.push("version");
  return parts.join(" · ");
}

export function ConversationsPage() {
  const { projectId = "" } = useParams();
  const conversations = useQuery({
    queryKey: ["conversations", projectId],
    queryFn: () => api<{ conversations: Conversation[] }>(`/api/v1/projects/${projectId}/conversations`),
    refetchInterval: (query) => {
      const rows = query.state.data?.conversations ?? [];
      return rows.some((row) => row.run_status === "queued" || row.run_status === "running" || row.run_status === "cancelling") ? 2000 : false;
    },
  });
  const tree = buildConversationTree(conversations.data?.conversations ?? []);
  const queryClient = useQueryClient();
  const [error, setError] = useState("");
  const stop = useMutation({
    mutationFn: (runId: string) => api(`/api/v1/runs/${runId}/cancel`, { method: "POST" }),
    onSuccess: () => {
      setError("");
      void queryClient.invalidateQueries({ queryKey: ["conversations", projectId] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not stop the run"),
  });

  return (
    <div className="page">
      <div className="page-narrow">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <PageHeading section="explore">Explore</PageHeading>
          <Link className={buttonVariants({ variant: "default" })} to={`/projects/${projectId}/explore`}>New conversation</Link>
        </div>
        {error ? <p role="alert" className="danger text-sm">{error}</p> : null}
        {conversations.isPending ? null : tree.length ? (
          <ul className="grid gap-1">
            {tree.map((node) => {
              const { conversation } = node;
              const title = displayConversationTitle(conversation.title, conversation.parent_conversation_id);
              const working = conversation.run_status ? WORKING.has(conversation.run_status) : false;
              const stopping = conversation.run_status === "cancelling" || (stop.isPending && stop.variables === conversation.latest_run_id);
              return (
                <li key={conversation.id} style={{ paddingLeft: node.depth * 16 }}>
                  <div className="flex items-center gap-1">
                    <Link className="nav-row flex min-w-0 flex-1 items-center gap-2" to={`/projects/${projectId}/conversations/${conversation.id}`}>
                      <KindMark branched={Boolean(conversation.parent_conversation_id)} status={conversation.run_status} />
                      <span className="min-w-0 flex-1 truncate">{title}</span>
                    </Link>
                    {(working || stopping) && conversation.latest_run_id ? (
                      <Button
                        type="button"
                        variant="ghost" size="sm"
                        disabled={stopping}
                        aria-label={`${stopping ? "Stopping" : "Stop"} ${title}`}
                        onClick={() => stop.mutate(conversation.latest_run_id!)}
                      ><Square aria-hidden />{stopping ? "Stopping…" : "Stop"}</Button>
                    ) : null}
                  </div>
                  {node.diff ? <p className="px-3 pb-1 text-xs text-[var(--muted)]">{node.diff}</p> : null}
                </li>
              );
            })}
          </ul>
        ) : (
          <div className="empty-state">
            <MessageSquare aria-hidden size={22} />
            <p className="font-medium">No conversations yet</p>
            <p className="muted text-sm">
              Ask the simulated engine a question and see every search it runs, every page it opens and what it cites.
            </p>
            <Link className={cn(buttonVariants({ variant: "outline" }), "mt-2")} to={`/projects/${projectId}/explore`}>Ask a first question</Link>
          </div>
        )}
      </div>
    </div>
  );
}

export function KindMark({ branched, status }: { branched: boolean; status?: string | null }) {
  const Icon = branched ? GitBranch : FolderRoot;
  const kind = branched ? "Branch" : "Root";
  const mark = runMark(status);
  const label = mark ? `${mark.label} ${kind}` : kind;
  return (
    <Tooltip content={label}>
      <span className={`kind-mark ${mark?.className ?? ""}`}>
        <Icon aria-hidden size={16} strokeWidth={2} />
        {mark ? <span className="sr-only">{mark.label}</span> : null}
        <span className="sr-only">{kind}</span>
      </span>
    </Tooltip>
  );
}
