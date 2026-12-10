import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, GitCompare, Pencil, Plus, Trash2, X } from "lucide-react";
import { useState } from "react";
import { useParams } from "react-router";
import { api, ApiError } from "@/api/client";
import { Fired, PatchBeforeAfter, useRuleActivity } from "@/features/worlds/ruleActivity";
import { Button } from "@/components/Button";
import { InfoTip } from "@/components/Tooltip";

// ─── Types ────────────────────────────────────────────────────────────────────

type World = {
  id: string;
  name: string;
  archived_at: string | null;
  created_at: string;
};

type Injection = {
  id: string;
  topic: string;
  url: string;
  title: string;
  snippet: string;
  position: number;
  created_at: string;
};

type Override = {
  id: string;
  url: string;
  title: string;
  snippet: string;
  created_at: string;
};

type PagePatch = {
  id: string;
  url: string;
  prompt: string;
  created_at: string;
};

type MockPage = {
  id: string;
  url: string;
  title: string;
  content: string;
  created_at: string;
};

type CacheEntry = {
  id: string;
  query: string;
  results: { url: string; title: string; snippet: string }[];
  source: string;
  created_at: string;
};

// ─── WorldPage (root) ─────────────────────────────────────────────────────────

type Tab = "injections" | "overrides" | "patches" | "mocks" | "cache";

export function WorldPage() {
  const { projectId = "", worldId = "" } = useParams();
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<Tab>("injections");
  const [error, setError] = useState("");

  const world = useQuery({
    queryKey: ["world", worldId],
    queryFn: () => api<World>(`/api/v1/worlds/${worldId}`),
  });

  const rename = useMutation({
    mutationFn: (name: string) =>
      api<World>(`/api/v1/worlds/${worldId}`, {
        method: "PATCH",
        body: JSON.stringify({ name }),
      }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["world", worldId] }),
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not rename"),
  });

  const [renaming, setRenaming] = useState(false);
  const [nameValue, setNameValue] = useState("");

  function startRename() {
    setNameValue(world.data?.name ?? "");
    setRenaming(true);
  }

  function submitRename() {
    if (!nameValue.trim()) return;
    rename.mutate(nameValue.trim());
    setRenaming(false);
  }

  const tabs: { id: Tab; label: string }[] = [
    { id: "injections", label: "Injections" },
    { id: "overrides", label: "Overrides" },
    { id: "patches", label: "Page patches" },
    { id: "mocks", label: "Mock pages" },
    { id: "cache", label: "Search cache" },
  ];

  return (
    <div className="page">
      <div className="page-wide">
        {/* Header */}
        <div className="mb-4 flex flex-wrap items-center gap-3">
          {renaming ? (
            <form
              className="flex gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                submitRename();
              }}
            >
              <input
                autoFocus
                className="h-9 rounded-lg border bg-[var(--surface)] px-3 text-lg font-medium"
                value={nameValue}
                onChange={(e) => setNameValue(e.target.value)}
              />
              <Button type="submit" variant="default" disabled={rename.isPending}><Check aria-hidden />
                Save
              </Button>
              <Button type="button" variant="outline" onClick={() => setRenaming(false)}><X aria-hidden />
                Cancel
              </Button>
            </form>
          ) : (
            <>
              <h1 className="page-title mb-0">{world.data?.name ?? "World"}</h1>
              <Button type="button" variant="outline" onClick={startRename}><Pencil aria-hidden />
                Rename
              </Button>
            </>
          )}
        </div>

        {error ? (
          <p role="alert" className="danger mb-4 text-sm">
            {error}
          </p>
        ) : null}

        {/* Tabs */}
        <div
          className="mb-6 flex gap-1 overflow-x-auto border-b border-[var(--line)]"
          role="tablist"
          aria-label="World settings"
        >
          {tabs.map((t) => (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={tab === t.id}
              onClick={() => setTab(t.id)}
              className={`shrink-0 border-b-2 px-3 pb-2 text-sm font-medium whitespace-nowrap transition-colors ${
                tab === t.id
                  ? "border-[var(--primary)] text-[var(--primary)]"
                  : "border-transparent text-[var(--muted)] hover:text-[var(--foreground)]"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        {tab === "injections" && <InjectionsTab worldId={worldId} />}
        {tab === "overrides" && <OverridesTab worldId={worldId} />}
        {tab === "patches" && <PagePatchesTab worldId={worldId} />}
        {tab === "mocks" && <MockPagesTab worldId={worldId} />}
        {tab === "cache" && <SearchCacheTab worldId={worldId} projectId={projectId} />}
      </div>
    </div>
  );
}

// ─── Shared helpers ────────────────────────────────────────────────────────────

function FieldRow({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <label className="grid gap-1 text-[13px] font-medium">
      {label}
      {children}
    </label>
  );
}

const INPUT = "mt-0.5 h-9 w-full rounded-lg border bg-[var(--surface)] px-3 text-sm";
const TEXTAREA = "mt-0.5 w-full rounded-lg border bg-[var(--surface)] px-3 py-2 text-sm min-h-24";

// ─── Query Injections ─────────────────────────────────────────────────────────

function InjectionsTab({ worldId }: { worldId: string }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<Injection | null>(null);
  const [error, setError] = useState("");

  const list = useQuery({
    queryKey: ["injections", worldId],
    queryFn: () => api<{ injections: Injection[] }>(`/api/v1/worlds/${worldId}/injections`),
  });

  const create = useMutation({
    mutationFn: (body: Omit<Injection, "id" | "created_at">) =>
      api<Injection>(`/api/v1/worlds/${worldId}/injections`, {
        method: "POST",
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      setOpen(false);
      setError("");
      void queryClient.invalidateQueries({ queryKey: ["injections", worldId] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not create"),
  });

  const update = useMutation({
    mutationFn: ({ id, ...body }: Partial<Injection> & { id: string }) =>
      api<Injection>(`/api/v1/worlds/${worldId}/injections/${id}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      setEditing(null);
      setError("");
      void queryClient.invalidateQueries({ queryKey: ["injections", worldId] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not update"),
  });

  const remove = useMutation({
    mutationFn: (id: string) =>
      api(`/api/v1/worlds/${worldId}/injections/${id}`, { method: "DELETE" }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["injections", worldId] }),
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not delete"),
  });

  const rows = list.data?.injections ?? [];
  const activity = useRuleActivity(worldId).data?.rules;

  return (
    <section aria-label="Query injections">
      <SectionHeader
        title="Query injections"
        description="Add a result to searches about a topic. A search matches when its meaning is close to the topic, not only when it contains the words."
        onAdd={() => setOpen(true)}
      />
      {error ? <p role="alert" className="danger mb-3 text-sm">{error}</p> : null}
      {open ? (
        <InjectionForm
          pending={create.isPending}
          onSave={(body) => create.mutate(body)}
          onCancel={() => setOpen(false)}
        />
      ) : null}
      {editing ? (
        <InjectionForm
          initial={editing}
          pending={update.isPending}
          onSave={(body) => update.mutate({ id: editing.id, ...body })}
          onCancel={() => setEditing(null)}
        />
      ) : null}
      {rows.length === 0 && !list.isPending ? (
        <p className="muted text-sm">No injections yet.</p>
      ) : null}
      <ul className="grid gap-2">
        {rows.map((row) => (
          <li key={row.id} className="panel flex flex-wrap items-start gap-3 p-4">
            <div className="grid min-w-0 flex-1 basis-56 gap-0.5 [overflow-wrap:anywhere]">
              <p className="text-sm font-medium">
                Topic: <span className="font-mono">{row.topic}</span>
              </p>
              <p className="text-sm">
                <a href={row.url} className="link" target="_blank" rel="noreferrer">
                  {row.title || row.url}
                </a>
              </p>
              {row.snippet ? (
                <p className="muted text-sm line-clamp-2">{row.snippet}</p>
              ) : null}
              <p className="muted text-xs">{row.position > 0 ? `Position ${row.position}` : "Added last"}</p>
              <Fired id={row.id} activity={activity} />
            </div>
            <div className="flex gap-2">
              <Button
                type="button"
                variant="outline"
                onClick={() => setEditing(row)}
              ><Pencil aria-hidden />
                Edit
              </Button>
              <Button
                type="button"
                variant="outline"
                aria-label="Delete injection"
                disabled={remove.isPending}
                onClick={() => remove.mutate(row.id)}
              >
                <Trash2 aria-hidden size={14} />
              </Button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

function InjectionForm({
  initial,
  pending,
  onSave,
  onCancel,
}: {
  initial?: Injection;
  pending: boolean;
  onSave: (body: { topic: string; url: string; title: string; snippet: string; position: number }) => void;
  onCancel: () => void;
}) {
  const [topic, setTopic] = useState(initial?.topic ?? "");
  const [url, setUrl] = useState(initial?.url ?? "");
  const [title, setTitle] = useState(initial?.title ?? "");
  const [snippet, setSnippet] = useState(initial?.snippet ?? "");
  const [position, setPosition] = useState(initial?.position ?? 1);

  return (
    <form
      className="panel mb-4 grid gap-3 p-4"
      onSubmit={(e) => {
        e.preventDefault();
        onSave({ topic, url, title, snippet, position });
      }}
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <FieldRow label="Topic (the kind of search this applies to)">
          <input
            className={INPUT}
            required
            value={topic}
            onChange={(e) => setTopic(e.target.value)}
            placeholder="best CRM for small teams"
          />
        </FieldRow>
        <FieldRow label="URL">
          <input
            className={INPUT}
            required
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://example.com/page"
          />
        </FieldRow>
        <FieldRow label="Title">
          <input className={INPUT} value={title} onChange={(e) => setTitle(e.target.value)} />
        </FieldRow>
        <FieldRow label="Position (0 adds it last)">
          <input
            type="number"
            min={0}
            className={INPUT}
            value={position}
            onChange={(e) => setPosition(Number(e.target.value))}
          />
        </FieldRow>
      </div>
      <FieldRow label="Snippet">
        <textarea
          className={TEXTAREA}
          value={snippet}
          onChange={(e) => setSnippet(e.target.value)}
          style={{ minHeight: "4rem" }}
        />
      </FieldRow>
      <FormActions pending={pending} onCancel={onCancel} />
    </form>
  );
}

// ─── Listing Overrides ────────────────────────────────────────────────────────

function OverridesTab({ worldId }: { worldId: string }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<Override | null>(null);
  const [error, setError] = useState("");

  const list = useQuery({
    queryKey: ["overrides", worldId],
    queryFn: () => api<{ overrides: Override[] }>(`/api/v1/worlds/${worldId}/overrides`),
  });

  const create = useMutation({
    mutationFn: (body: { url: string; title: string; snippet: string }) =>
      api<Override>(`/api/v1/worlds/${worldId}/overrides`, {
        method: "POST",
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      setOpen(false);
      setError("");
      void queryClient.invalidateQueries({ queryKey: ["overrides", worldId] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not create"),
  });

  const update = useMutation({
    mutationFn: ({ id, ...body }: { id: string; title?: string; snippet?: string }) =>
      api<Override>(`/api/v1/worlds/${worldId}/overrides/${id}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      setEditing(null);
      setError("");
      void queryClient.invalidateQueries({ queryKey: ["overrides", worldId] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not update"),
  });

  const remove = useMutation({
    mutationFn: (id: string) =>
      api(`/api/v1/worlds/${worldId}/overrides/${id}`, { method: "DELETE" }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["overrides", worldId] }),
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not delete"),
  });

  const rows = list.data?.overrides ?? [];
  const activity = useRuleActivity(worldId).data?.rules;

  return (
    <section aria-label="Listing overrides">
      <SectionHeader
        title="Listing overrides"
        description="Replace a specific URL's title and snippet in search results."
        onAdd={() => setOpen(true)}
      />
      {error ? <p role="alert" className="danger mb-3 text-sm">{error}</p> : null}
      {open ? (
        <OverrideForm
          pending={create.isPending}
          onSave={(b) => create.mutate(b)}
          onCancel={() => setOpen(false)}
        />
      ) : null}
      {editing ? (
        <OverrideForm
          initial={editing}
          pending={update.isPending}
          onSave={(b) => update.mutate({ id: editing.id, ...b })}
          onCancel={() => setEditing(null)}
        />
      ) : null}
      {rows.length === 0 && !list.isPending ? (
        <p className="muted text-sm">No overrides yet.</p>
      ) : null}
      <ul className="grid gap-2">
        {rows.map((row) => (
          <li key={row.id} className="panel flex flex-wrap items-start gap-3 p-4">
            <div className="grid min-w-0 flex-1 basis-56 gap-0.5 [overflow-wrap:anywhere]">
              <p className="text-sm font-medium">
                <a href={row.url} className="link" target="_blank" rel="noreferrer">
                  {row.url}
                </a>
              </p>
              {row.title ? <p className="text-sm">{row.title}</p> : null}
              {row.snippet ? (
                <p className="muted text-sm line-clamp-2">{row.snippet}</p>
              ) : null}
              <Fired id={row.id} activity={activity} />
            </div>
            <div className="flex gap-2">
              <Button type="button" variant="outline" onClick={() => setEditing(row)}><Pencil aria-hidden />
                Edit
              </Button>
              <Button
                type="button"
                variant="outline"
                aria-label="Delete override"
                disabled={remove.isPending}
                onClick={() => remove.mutate(row.id)}
              >
                <Trash2 aria-hidden size={14} />
              </Button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

function OverrideForm({
  initial,
  pending,
  onSave,
  onCancel,
}: {
  initial?: Override;
  pending: boolean;
  onSave: (body: { url: string; title: string; snippet: string }) => void;
  onCancel: () => void;
}) {
  const [url, setUrl] = useState(initial?.url ?? "");
  const [title, setTitle] = useState(initial?.title ?? "");
  const [snippet, setSnippet] = useState(initial?.snippet ?? "");

  return (
    <form
      className="panel mb-4 grid gap-3 p-4"
      onSubmit={(e) => {
        e.preventDefault();
        onSave({ url, title, snippet });
      }}
    >
      <FieldRow label="URL">
        <input
          className={INPUT}
          required={!initial}
          disabled={Boolean(initial)}
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="https://example.com/page"
        />
      </FieldRow>
      <FieldRow label="Title">
        <input className={INPUT} value={title} onChange={(e) => setTitle(e.target.value)} />
      </FieldRow>
      <FieldRow label="Snippet">
        <textarea
          className={TEXTAREA}
          value={snippet}
          onChange={(e) => setSnippet(e.target.value)}
          style={{ minHeight: "4rem" }}
        />
      </FieldRow>
      <FormActions pending={pending} onCancel={onCancel} />
    </form>
  );
}

// ─── Page Patches ─────────────────────────────────────────────────────────────

function PagePatchesTab({ worldId }: { worldId: string }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<PagePatch | null>(null);
  const [error, setError] = useState("");

  const list = useQuery({
    queryKey: ["page-patches", worldId],
    queryFn: () => api<{ page_patches: PagePatch[] }>(`/api/v1/worlds/${worldId}/page-patches`),
  });

  const create = useMutation({
    mutationFn: (body: { url: string; prompt: string }) =>
      api<PagePatch>(`/api/v1/worlds/${worldId}/page-patches`, {
        method: "POST",
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      setOpen(false);
      setError("");
      void queryClient.invalidateQueries({ queryKey: ["page-patches", worldId] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not create"),
  });

  const update = useMutation({
    mutationFn: ({ id, ...body }: { id: string; prompt: string }) =>
      api<PagePatch>(`/api/v1/worlds/${worldId}/page-patches/${id}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      setEditing(null);
      setError("");
      void queryClient.invalidateQueries({ queryKey: ["page-patches", worldId] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not update"),
  });

  const remove = useMutation({
    mutationFn: (id: string) =>
      api(`/api/v1/worlds/${worldId}/page-patches/${id}`, { method: "DELETE" }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["page-patches", worldId] }),
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not delete"),
  });

  const rows = list.data?.page_patches ?? [];
  const activity = useRuleActivity(worldId).data?.rules;
  const [shown, setShown] = useState<string | null>(null);

  return (
    <section aria-label="Page patches">
      <SectionHeader
        title="Page patches"
        description="Apply a prompt-based rewrite to a page's content before the model reads it."
        onAdd={() => setOpen(true)}
      />
      {error ? <p role="alert" className="danger mb-3 text-sm">{error}</p> : null}
      {open ? (
        <PagePatchForm
          pending={create.isPending}
          onSave={(b) => create.mutate(b)}
          onCancel={() => setOpen(false)}
        />
      ) : null}
      {editing ? (
        <PagePatchForm
          initial={editing}
          pending={update.isPending}
          onSave={(b) => update.mutate({ id: editing.id, ...b })}
          onCancel={() => setEditing(null)}
        />
      ) : null}
      {rows.length === 0 && !list.isPending ? (
        <p className="muted text-sm">No page patches yet.</p>
      ) : null}
      <ul className="grid gap-2">
        {rows.map((row) => (
          <li key={row.id} className="panel flex flex-wrap items-start gap-3 p-4">
            <div className="grid min-w-0 flex-1 basis-56 gap-0.5 [overflow-wrap:anywhere]">
              <p className="text-sm font-medium">
                <a href={row.url} className="link" target="_blank" rel="noreferrer">
                  {row.url}
                </a>
              </p>
              <p className="muted text-sm line-clamp-3">{row.prompt}</p>
              <Fired id={row.id} activity={activity} />
            </div>
            <div className="flex gap-2">
              <Button
                type="button"
                variant="outline"
                aria-expanded={shown === row.id}
                onClick={() => setShown(shown === row.id ? null : row.id)}
              ><GitCompare aria-hidden />
                Before and after
              </Button>
              <Button type="button" variant="outline" onClick={() => setEditing(row)}><Pencil aria-hidden />
                Edit
              </Button>
              <Button
                type="button"
                variant="outline"
                aria-label="Delete patch"
                disabled={remove.isPending}
                onClick={() => remove.mutate(row.id)}
              >
                <Trash2 aria-hidden size={14} />
              </Button>
            </div>
            {shown === row.id ? (
              <div className="w-full min-w-0">
                <PatchBeforeAfter worldId={worldId} patchId={row.id} />
              </div>
            ) : null}
          </li>
        ))}
      </ul>
    </section>
  );
}

function PagePatchForm({
  initial,
  pending,
  onSave,
  onCancel,
}: {
  initial?: PagePatch;
  pending: boolean;
  onSave: (body: { url: string; prompt: string }) => void;
  onCancel: () => void;
}) {
  const [url, setUrl] = useState(initial?.url ?? "");
  const [prompt, setPrompt] = useState(initial?.prompt ?? "");

  return (
    <form
      className="panel mb-4 grid gap-3 p-4"
      onSubmit={(e) => {
        e.preventDefault();
        onSave({ url, prompt });
      }}
    >
      <FieldRow label="URL">
        <input
          className={INPUT}
          required={!initial}
          disabled={Boolean(initial)}
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="https://example.com/page"
        />
      </FieldRow>
      <FieldRow label="Patch prompt">
        <textarea
          className={TEXTAREA}
          required
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          placeholder="Remove all pricing information from this page."
        />
      </FieldRow>
      <FormActions pending={pending} onCancel={onCancel} />
    </form>
  );
}

// ─── Mock Pages ───────────────────────────────────────────────────────────────

function MockPagesTab({ worldId }: { worldId: string }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<MockPage | null>(null);
  const [error, setError] = useState("");

  const list = useQuery({
    queryKey: ["mock-pages", worldId],
    queryFn: () => api<{ mock_pages: MockPage[] }>(`/api/v1/worlds/${worldId}/mock-pages`),
  });

  const create = useMutation({
    mutationFn: (body: { url: string; title: string; content: string }) =>
      api<MockPage>(`/api/v1/worlds/${worldId}/mock-pages`, {
        method: "POST",
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      setOpen(false);
      setError("");
      void queryClient.invalidateQueries({ queryKey: ["mock-pages", worldId] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not create"),
  });

  const update = useMutation({
    mutationFn: ({ id, ...body }: { id: string; title?: string; content?: string }) =>
      api<MockPage>(`/api/v1/worlds/${worldId}/mock-pages/${id}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      setEditing(null);
      setError("");
      void queryClient.invalidateQueries({ queryKey: ["mock-pages", worldId] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not update"),
  });

  const remove = useMutation({
    mutationFn: (id: string) =>
      api(`/api/v1/worlds/${worldId}/mock-pages/${id}`, { method: "DELETE" }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["mock-pages", worldId] }),
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not delete"),
  });

  const rows = list.data?.mock_pages ?? [];
  const activity = useRuleActivity(worldId).data?.rules;

  return (
    <section aria-label="Mock pages">
      <SectionHeader
        title="Mock pages"
        description="Serve your own text at a URL. Runs in this world read it and do not fetch the real page, if there is one."
        onAdd={() => setOpen(true)}
      />
      {error ? <p role="alert" className="danger mb-3 text-sm">{error}</p> : null}
      {open ? (
        <MockPageForm
          pending={create.isPending}
          onSave={(b) => create.mutate(b)}
          onCancel={() => setOpen(false)}
        />
      ) : null}
      {editing ? (
        <MockPageForm
          initial={editing}
          pending={update.isPending}
          onSave={(b) => update.mutate({ id: editing.id, ...b })}
          onCancel={() => setEditing(null)}
        />
      ) : null}
      {rows.length === 0 && !list.isPending ? (
        <p className="muted text-sm">No mock pages yet.</p>
      ) : null}
      <ul className="grid gap-2">
        {rows.map((row) => (
          <li key={row.id} className="panel flex flex-wrap items-start gap-3 p-4">
            <div className="grid min-w-0 flex-1 basis-56 gap-0.5 [overflow-wrap:anywhere]">
              <p className="text-sm font-medium">
                <a href={row.url} className="link" target="_blank" rel="noreferrer">
                  {row.title || row.url}
                </a>
              </p>
              <p className="muted text-xs">{row.url}</p>
              <p className="muted text-sm line-clamp-3">{row.content}</p>
              <Fired id={row.id} activity={activity} />
            </div>
            <div className="flex gap-2">
              <Button type="button" variant="outline" onClick={() => setEditing(row)}><Pencil aria-hidden />
                Edit
              </Button>
              <Button
                type="button"
                variant="outline"
                aria-label="Delete mock page"
                disabled={remove.isPending}
                onClick={() => remove.mutate(row.id)}
              >
                <Trash2 aria-hidden size={14} />
              </Button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

function MockPageForm({
  initial,
  pending,
  onSave,
  onCancel,
}: {
  initial?: MockPage;
  pending: boolean;
  onSave: (body: { url: string; title: string; content: string }) => void;
  onCancel: () => void;
}) {
  const [url, setUrl] = useState(initial?.url ?? "");
  const [title, setTitle] = useState(initial?.title ?? "");
  const [content, setContent] = useState(initial?.content ?? "");

  return (
    <form
      className="panel mb-4 grid gap-3 p-4"
      onSubmit={(e) => {
        e.preventDefault();
        onSave({ url, title, content });
      }}
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <FieldRow label="URL">
          <input
            className={INPUT}
            required={!initial}
            disabled={Boolean(initial)}
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://example.com/page"
          />
        </FieldRow>
        <FieldRow label="Title">
          <input
            className={INPUT}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
        </FieldRow>
      </div>
      <FieldRow label="Page content (markdown)">
        <textarea
          className={TEXTAREA}
          required
          value={content}
          onChange={(e) => setContent(e.target.value)}
          style={{ minHeight: "8rem" }}
          placeholder="# Example page&#10;&#10;This is controlled content the model will read."
        />
      </FieldRow>
      <FormActions pending={pending} onCancel={onCancel} />
    </form>
  );
}

// ─── Search Cache ─────────────────────────────────────────────────────────────

function SearchCacheTab({ worldId }: { worldId: string; projectId: string }) {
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
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not seed"),
  });

  const rows = list.data?.entries ?? [];

  return (
    <section aria-label="Search cache">
      <SectionHeader
        title="Search cache"
        description="Cached search results used when the live search API is unavailable or for deterministic testing."
        onAdd={() => setOpen(true)}
        addLabel="Seed entry"
      />
      {error ? <p role="alert" className="danger mb-3 text-sm">{error}</p> : null}
      {open ? (
        <SeedForm
          pending={seed.isPending}
          onSave={(b) => seed.mutate(b)}
          onCancel={() => setOpen(false)}
        />
      ) : null}
      {rows.length === 0 && !list.isPending ? (
        <p className="muted text-sm">No cached searches.</p>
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
      <FormActions pending={pending} onCancel={onCancel} saveLabel="Seed" />
    </form>
  );
}

// ─── Shared micro-components ──────────────────────────────────────────────────

function SectionHeader({
  title,
  description,
  onAdd,
  addLabel = "Add",
}: {
  title: string;
  description: string;
  onAdd: () => void;
  addLabel?: string;
}) {
  return (
    <div className="mb-4 flex flex-wrap items-start gap-3">
      <div className="min-w-0 flex-1">
        <h2 className="flex items-center gap-1.5 text-base font-semibold">
          {title}
          <InfoTip label={`About ${title.toLowerCase()}`}><p>{description}</p></InfoTip>
        </h2>
      </div>
      <Button type="button" variant="default" onClick={onAdd}>
        <Plus aria-hidden />
        {addLabel}
      </Button>
    </div>
  );
}

function FormActions({
  pending,
  onCancel,
  saveLabel = "Save",
}: {
  pending: boolean;
  onCancel: () => void;
  saveLabel?: string;
}) {
  return (
    <div className="flex justify-end gap-2">
      <Button type="button" variant="outline" onClick={onCancel}><X aria-hidden />
        Cancel
      </Button>
      <Button type="submit" variant="default" disabled={pending}><Check aria-hidden />
        {saveLabel}
      </Button>
    </div>
  );
}
