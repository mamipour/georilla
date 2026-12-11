import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { GitCompare, Pencil, Plus, Trash2, X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { api, ApiError } from "@/api/client";
import { Badge } from "@/components/Badge";
import { Button, buttonVariants } from "@/components/Button";
import { Dialog, DialogClose, DialogTitle } from "@/components/Dialog";
import { Fired, PatchBeforeAfter, useRuleActivity } from "@/features/changes/ruleActivity";
import {
  InjectionForm, MockPageForm, OverrideForm, PagePatchForm,
  type Injection, type MockPage, type Override, type PagePatch,
} from "@/features/changes/ruleForms";

type Kind = "mock" | "patch" | "injection" | "override";

/** The four things a change can do, in the words a person would use for them. */
const KINDS: Record<Kind, { tag: string; add: string; title: string; path: string; help: string }> = {
  mock: {
    tag: "New page", add: "New page", title: "A page with your text", path: "mock-pages",
    help: "The engine reads your text at this address and does not fetch the real page. Use an address that does not exist yet to test a new page.",
  },
  patch: {
    tag: "Page rewrite", add: "Rewrite a page", title: "Rewrite a page", path: "page-patches",
    help: "Describe the edit in a sentence. It is applied to the page's real text the first time a run opens the page.",
  },
  injection: {
    tag: "Search result", add: "Put a page in search results", title: "Put a page in search results", path: "injections",
    help: "Adds a result to searches about a topic. A search matches when its meaning is close to the topic, not only when it contains the words.",
  },
  override: {
    tag: "Search listing", add: "Reword a search listing", title: "Reword a search listing", path: "overrides",
    help: "Replaces the title and snippet a page is listed with in search results.",
  },
};
const ORDER: Kind[] = ["mock", "patch", "injection", "override"];

type Row =
  | { kind: "mock"; rule: MockPage }
  | { kind: "patch"; rule: PagePatch }
  | { kind: "injection"; rule: Injection }
  | { kind: "override"; rule: Override };

type Open = { kind: Kind; row?: Row };

function useRules(worldId: string | null) {
  const enabled = Boolean(worldId);
  const mocks = useQuery({ queryKey: ["mock-pages", worldId], enabled, queryFn: () => api<{ mock_pages: MockPage[] }>(`/api/v1/worlds/${worldId}/mock-pages`) });
  const patches = useQuery({ queryKey: ["page-patches", worldId], enabled, queryFn: () => api<{ page_patches: PagePatch[] }>(`/api/v1/worlds/${worldId}/page-patches`) });
  const injections = useQuery({ queryKey: ["injections", worldId], enabled, queryFn: () => api<{ injections: Injection[] }>(`/api/v1/worlds/${worldId}/injections`) });
  const overrides = useQuery({ queryKey: ["overrides", worldId], enabled, queryFn: () => api<{ overrides: Override[] }>(`/api/v1/worlds/${worldId}/overrides`) });
  const rows: Row[] = [
    ...(mocks.data?.mock_pages ?? []).map((rule) => ({ kind: "mock" as const, rule })),
    ...(patches.data?.page_patches ?? []).map((rule) => ({ kind: "patch" as const, rule })),
    ...(injections.data?.injections ?? []).map((rule) => ({ kind: "injection" as const, rule })),
    ...(overrides.data?.overrides ?? []).map((rule) => ({ kind: "override" as const, rule })),
  ];
  const loading = enabled && (mocks.isPending || patches.isPending || injections.isPending || overrides.isPending);
  return { rows, loading };
}

/** One row's two lines: what it touches, and what it does there. */
function describe(row: Row): { main: string; href: string; detail: string } {
  switch (row.kind) {
    case "mock":
      return { main: row.rule.url, href: row.rule.url, detail: row.rule.title ? `A page with your text: “${row.rule.title}”` : "A page with your text" };
    case "patch":
      return { main: row.rule.url, href: row.rule.url, detail: row.rule.prompt };
    case "injection":
      return {
        main: row.rule.title || row.rule.url,
        href: row.rule.url,
        detail: `${row.rule.position > 0 ? `Shown at position ${row.rule.position}` : "Shown last"} when an engine searches for “${row.rule.topic}”`,
      };
    case "override":
      return { main: row.rule.url, href: row.rule.url, detail: row.rule.title ? `Listed as “${row.rule.title}”` : "Listed with a new snippet" };
  }
}

/** What a change does, as one list, and the buttons that add to it.
 *
 *  `worldId` may be empty while nothing has been added yet: `ensure` then makes the world on the
 *  first save, so opening a form never creates anything. */
export function ChangeEditor({
  projectId, worldId, ensure, showActivity = false, canAdd = true, heading,
}: {
  projectId: string;
  worldId: string | null;
  ensure?: () => Promise<string>;
  /** Show how often each rule fired, and a page rewrite's before and after. */
  showActivity?: boolean;
  canAdd?: boolean;
  /** A line above the list, e.g. where the change came from. */
  heading?: ReactNode;
}) {
  const queryClient = useQueryClient();
  const { rows, loading } = useRules(worldId);
  const activity = useRuleActivity(showActivity ? worldId : null).data?.rules;
  const [open, setOpen] = useState<Open | null>(null);
  const [shown, setShown] = useState<string | null>(null);
  const [error, setError] = useState("");

  function refresh(target: string, kind: Kind) {
    void queryClient.invalidateQueries({ queryKey: [KINDS[kind].path, target] });
    void queryClient.invalidateQueries({ queryKey: ["world-rules", target] });
    void queryClient.invalidateQueries({ queryKey: ["rule-activity", target] });
    void queryClient.invalidateQueries({ queryKey: ["changes", projectId] });
    void queryClient.invalidateQueries({ queryKey: ["experiments", projectId] });
  }

  const save = useMutation({
    mutationFn: async ({ kind, id, body }: { kind: Kind; id?: string; body: Record<string, unknown> }) => {
      const target = worldId ?? (ensure ? await ensure() : "");
      if (!target) throw new Error("No change to save into");
      await api(`/api/v1/worlds/${target}/${KINDS[kind].path}${id ? `/${id}` : ""}`, {
        method: id ? "PATCH" : "POST",
        body: JSON.stringify(body),
      });
      return { target, kind };
    },
    onSuccess: ({ target, kind }) => {
      setOpen(null);
      setError("");
      refresh(target, kind);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not save"),
  });

  const remove = useMutation({
    mutationFn: async (row: Row) => {
      await api(`/api/v1/worlds/${worldId}/${KINDS[row.kind].path}/${row.rule.id}`, { method: "DELETE" });
      return row.kind;
    },
    onSuccess: (kind) => {
      setError("");
      if (worldId) refresh(worldId, kind);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not remove"),
  });

  const close = () => { setOpen(null); setError(""); };
  const formProps = { pending: save.isPending, onCancel: close };
  const id = open?.row?.rule.id;

  return (
    <div className="grid gap-3.5">
      <ul className="change-list" aria-label="Changes">
        {heading ? <li className="change-list-head">{heading}</li> : null}
        {loading ? <li className="muted px-3.5 py-3 text-sm">Loading…</li> : null}
        {!loading && rows.length === 0 ? (
          <li className="muted px-3.5 py-3 text-sm">{canAdd ? "Nothing changed yet. Add the first change below." : "Nothing is changed."}</li>
        ) : null}
        {rows.map((row) => {
          const text = describe(row);
          const label = `${KINDS[row.kind].tag.toLowerCase()}: ${text.main}`;
          return (
            <li key={row.rule.id} className="change-row">
              <Badge kind="tag">{KINDS[row.kind].tag}</Badge>
              <div className="grid min-w-0 flex-1 basis-64 gap-0.5 [overflow-wrap:anywhere]">
                <a href={text.href} className="font-medium hover:underline" target="_blank" rel="noreferrer">{text.main}</a>
                <p className="muted line-clamp-2 text-[13px]">{text.detail}</p>
                {showActivity ? <Fired id={row.rule.id} activity={activity} /> : null}
              </div>
              <div className="flex items-center gap-1">
                {showActivity && row.kind === "patch" ? (
                  <Button type="button" variant="outline" aria-expanded={shown === row.rule.id} onClick={() => setShown(shown === row.rule.id ? null : row.rule.id)}>
                    <GitCompare aria-hidden />Before and after
                  </Button>
                ) : null}
                <Button type="button" variant="ghost" size="icon-sm" aria-label={`Edit ${label}`} onClick={() => setOpen({ kind: row.kind, row })}>
                  <Pencil aria-hidden />
                </Button>
                <Button type="button" variant="ghost" size="icon-sm" aria-label={`Remove ${label}`} disabled={remove.isPending} onClick={() => remove.mutate(row)}>
                  <Trash2 aria-hidden />
                </Button>
              </div>
              {shown === row.rule.id && worldId ? (
                <div className="w-full min-w-0"><PatchBeforeAfter worldId={worldId} patchId={row.rule.id} /></div>
              ) : null}
            </li>
          );
        })}
      </ul>
      {error && !open ? <p role="alert" className="danger text-sm">{error}</p> : null}
      {canAdd ? (
        <div className="grid gap-2" role="group" aria-label="Add a change">
          <span className="text-[13px] font-medium">Add a change</span>
          <div className="flex flex-wrap gap-2">
            {ORDER.map((kind) => (
              <Button key={kind} type="button" variant="outline" onClick={() => setOpen({ kind })}><Plus aria-hidden />{KINDS[kind].add}</Button>
            ))}
          </div>
        </div>
      ) : null}

      <Dialog open={Boolean(open)} onClose={close} labelledBy="change-rule-title" className="max-w-[600px] p-6">
        {open ? (
          <div className="grid gap-4">
            <div className="flex items-start justify-between gap-3">
              <div className="grid gap-1">
                <DialogTitle id="change-rule-title" className="text-xl font-medium tracking-[-0.02em]">
                  {open.row ? `Edit ${KINDS[open.kind].tag.toLowerCase()}` : KINDS[open.kind].title}
                </DialogTitle>
                <p className="muted text-sm">{KINDS[open.kind].help}</p>
              </div>
              <DialogClose className={buttonVariants({ variant: "ghost", size: "icon-sm", className: "icon-plain" })} aria-label="Close"><X aria-hidden /></DialogClose>
            </div>
            {error ? <p role="alert" className="danger text-sm">{error}</p> : null}
            {open.kind === "mock" ? (
              <MockPageForm initial={open.row?.kind === "mock" ? open.row.rule : undefined} {...formProps} onSave={(body) => save.mutate({ kind: "mock", id, body })} />
            ) : null}
            {open.kind === "patch" ? (
              <PagePatchForm initial={open.row?.kind === "patch" ? open.row.rule : undefined} {...formProps} onSave={(body) => save.mutate({ kind: "patch", id, body })} />
            ) : null}
            {open.kind === "injection" ? (
              <InjectionForm initial={open.row?.kind === "injection" ? open.row.rule : undefined} {...formProps} onSave={(body) => save.mutate({ kind: "injection", id, body })} />
            ) : null}
            {open.kind === "override" ? (
              <OverrideForm initial={open.row?.kind === "override" ? open.row.rule : undefined} {...formProps} onSave={(body) => save.mutate({ kind: "override", id, body })} />
            ) : null}
          </div>
        ) : null}
      </Dialog>
    </div>
  );
}
