import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, ArchiveRestore, Check, Pencil, Plus, X } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { api, ApiError } from "@/api/client";
import { Dialog, DialogClose, DialogTitle } from "@/components/Dialog";
import { SiteIcon, useSite } from "@/components/SiteIcon";
import { PageHeading } from "@/components/sections";
import { Button, buttonVariants } from "@/components/Button";

type Project = { id: string; name: string; website_url: string; description: string; archived_at?: string | null };
type Patch = { id: string; name?: string; description?: string; archived?: boolean };

export function ProjectList() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [website, setWebsite] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [showArchived, setShowArchived] = useState(false);
  const [adding, setAdding] = useState(false);
  const closeAdd = () => { setAdding(false); setError(""); };
  const projects = useQuery({
    queryKey: ["projects", "all"],
    queryFn: () => api<{ projects: Project[] }>("/api/v1/projects?include_archived=true"),
  });
  const create = useMutation({
    mutationFn: () => api<Project>("/api/v1/projects", { method: "POST", body: JSON.stringify({ name, website_url: website, description }) }),
    onSuccess: (project) => {
      setName("");
      setWebsite("");
      setDescription("");
      setError("");
      setAdding(false);
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      navigate(`/projects/${project.id}`);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not create the project"),
  });
  const patch = useMutation({
    mutationFn: ({ id, ...body }: Patch) => api<Project>(`/api/v1/projects/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
    onSuccess: () => {
      setError("");
      setEditing(null);
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not update the project"),
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    create.mutate();
  }

  const all = projects.data?.projects ?? [];
  const active = all.filter((project) => !project.archived_at);
  const archived = all.filter((project) => project.archived_at);

  return (
    <div className="page">
    <div className="mx-auto w-full max-w-3xl">
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <PageHeading section="projects">Projects</PageHeading>
        <Button type="button" variant="default" onClick={() => { setError(""); setAdding(true); }}><Plus aria-hidden />New project</Button>
      </div>
      {projects.isSuccess && active.length === 0 ? <p className="muted text-sm">No projects yet. A project is one brand or site whose place in AI answers you want to study. Click <strong>New project</strong> to add one.</p> : null}
      <ul className="grid gap-3" aria-label="Active projects">
        {active.map((project) => (
          <ProjectRow
            key={project.id}
            project={project}
            editing={editing === project.id}
            pending={patch.isPending}
            error={editing === project.id ? error : ""}
            onEdit={() => { setEditing(project.id); setError(""); }}
            onCancel={() => { setEditing(null); setError(""); }}
            onSave={(body) => patch.mutate({ id: project.id, ...body })}
            onArchive={() => patch.mutate({ id: project.id, archived: true })}
          />
        ))}
      </ul>
      {archived.length ? (
        <section className="mt-8 grid gap-3" aria-label="Archived projects">
          <Button type="button" variant="ghost" size="sm" className="w-fit" aria-expanded={showArchived} onClick={() => setShowArchived((current) => !current)}>
            {showArchived ? "Hide" : "Show"} archived ({archived.length})
          </Button>
          {showArchived ? (
            <ul className="grid gap-3">
              {archived.map((project) => (
                <li key={project.id} className="panel flex flex-wrap items-center justify-between gap-3 px-5 py-4 opacity-80">
                  <div className="min-w-0">
                    <p className="truncate">{project.name}</p>
                    <p className="muted truncate text-sm">{project.website_url}</p>
                  </div>
                  <Button type="button" variant="outline" size="sm" disabled={patch.isPending} onClick={() => patch.mutate({ id: project.id, archived: false })}><ArchiveRestore aria-hidden />Restore</Button>
                </li>
              ))}
            </ul>
          ) : null}
        </section>
      ) : null}
      <Dialog open={adding} onClose={closeAdd} labelledBy="new-project-title" className="max-w-[520px] p-6">
        <form onSubmit={onSubmit} className="grid gap-4">
          <div className="flex items-start justify-between gap-3">
            <DialogTitle id="new-project-title" className="text-xl font-medium tracking-[-0.02em]">New project</DialogTitle>
            <DialogClose className={buttonVariants({ variant: "ghost", size: "icon-sm", className: "icon-plain" })} aria-label="Close"><X aria-hidden /></DialogClose>
          </div>
          <label className="text-[13px] font-medium" htmlFor="project-name">Name<input id="project-name" autoFocus className="mt-1.5 h-11 w-full rounded-xl border bg-[var(--surface)] px-3" value={name} onChange={(event) => setName(event.target.value)} /></label>
          <label className="text-[13px] font-medium" htmlFor="website">Website<input id="website" className="mt-1.5 h-11 w-full rounded-xl border bg-[var(--surface)] px-3" value={website} onChange={(event) => setWebsite(event.target.value)} placeholder="example.com" /></label>
          <label className="text-[13px] font-medium" htmlFor="description">Description<textarea id="description" className="mt-1.5 w-full rounded-xl border bg-[var(--surface)] px-3 py-2" value={description} onChange={(event) => setDescription(event.target.value)} /></label>
          {error && !editing ? <p role="alert" className="text-[var(--destructive)]">{error}</p> : null}
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={closeAdd}><X aria-hidden />Cancel</Button>
            <Button variant="default" disabled={!name.trim() || !website.trim() || create.isPending} type="submit"><Plus aria-hidden />Create project</Button>
          </div>
        </form>
      </Dialog>
    </div>
    </div>
  );
}

function ProjectRow({
  project,
  editing,
  pending,
  error,
  onEdit,
  onCancel,
  onSave,
  onArchive,
}: {
  project: Project;
  editing: boolean;
  pending: boolean;
  error: string;
  onEdit: () => void;
  onCancel: () => void;
  onSave: (body: { name: string; description: string }) => void;
  onArchive: () => void;
}) {
  const [confirm, setConfirm] = useState(false);
  if (editing) return <EditRow project={project} pending={pending} error={error} onCancel={onCancel} onSave={onSave} />;
  return (
    <li className="panel flex flex-wrap items-center justify-between gap-3 px-5 py-4">
      <Link className="flex min-w-0 flex-1 items-center gap-4" to={`/projects/${project.id}`}>
        <SiteIcon projectId={project.id} name={project.name} />
        <span className="min-w-0 flex-1">
          <span className="block truncate">{project.name}</span>
          <span className="mt-1 block truncate text-[var(--muted)]">{project.website_url}</span>
          <SiteTitle project={project} />
          {project.description ? <span className="muted mt-1 block truncate text-sm">{project.description}</span> : null}
        </span>
      </Link>
      <div className="flex shrink-0 gap-2">
        {confirm ? (
          <>
            <Button type="button" variant="ghost" size="sm" onClick={() => setConfirm(false)}>Keep</Button>
            <Button type="button" variant="destructive" size="sm" disabled={pending} onClick={() => { setConfirm(false); onArchive(); }}><Archive aria-hidden />Confirm archive</Button>
          </>
        ) : (
          <>
            <Button type="button" variant="ghost" size="sm" aria-label={`Edit ${project.name}`} onClick={onEdit}><Pencil aria-hidden />Edit</Button>
            <Button type="button" variant="ghost" size="sm" aria-label={`Archive ${project.name}`} onClick={() => setConfirm(true)}><Archive aria-hidden />Archive</Button>
          </>
        )}
      </div>
    </li>
  );
}

function EditRow({
  project,
  pending,
  error,
  onCancel,
  onSave,
}: {
  project: Project;
  pending: boolean;
  error: string;
  onCancel: () => void;
  onSave: (body: { name: string; description: string }) => void;
}) {
  const [name, setName] = useState(project.name);
  // An empty description starts as the site's page title, which can be kept, changed or cleared.
  const siteTitle = useSite(project.id).data?.title ?? "";
  const [typed, setDescription] = useState<string | null>(project.description || null);
  const description = typed ?? siteTitle;
  return (
    <li className="panel px-5 py-4">
      <form
        className="grid gap-3"
        aria-label={`Edit ${project.name}`}
        onSubmit={(event) => { event.preventDefault(); onSave({ name, description }); }}
        onKeyDown={(event) => { if (event.key === "Escape") onCancel(); }}
      >
        <label className="text-[13px] font-medium" htmlFor={`edit-name-${project.id}`}>Project name
          <input id={`edit-name-${project.id}`} className="mt-1.5 h-10 w-full rounded-xl border bg-[var(--surface)] px-3" value={name} onChange={(event) => setName(event.target.value)} />
        </label>
        <label className="text-[13px] font-medium" htmlFor={`edit-description-${project.id}`}>Project description
          <textarea id={`edit-description-${project.id}`} className="mt-1.5 w-full rounded-xl border bg-[var(--surface)] px-3 py-2" value={description} onChange={(event) => setDescription(event.target.value)} />
        </label>
        <p className="muted text-xs">Website: {project.website_url}. The website is fixed once a project exists.</p>
        {error ? <p role="alert" className="text-[var(--destructive)]">{error}</p> : null}
        <div className="flex gap-2">
          <Button type="submit" variant="default" disabled={pending || !name.trim()}><Check aria-hidden />Save</Button>
          <Button type="button" variant="secondary" onClick={onCancel}><X aria-hidden />Cancel</Button>
        </div>
      </form>
    </li>
  );
}

function SiteTitle({ project }: { project: Project }) {
  const title = useSite(project.id).data?.title;
  if (!title || title === project.name || title === project.description.trim()) return null;
  return <span className="muted mt-0.5 block truncate text-sm" title={title}>{title}</span>;
}
