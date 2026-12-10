import { Copy, Link2, Unlink } from "lucide-react";
import { dateText } from "@/lib/dates";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, ApiError } from "@/api/client";
import { shareUrl, type ShareLink } from "@/features/validate/types";
import { Button } from "@/components/Button";
import { InfoTip } from "@/components/Tooltip";
import { Badge } from "@/components/Badge";

const when = (value: string) => dateText(value);

/** Makes a read-only link and shows it once: the server keeps only a digest of it. */
export function ShareButton({ projectId, kind, experimentId, label }: { projectId: string; kind: ShareLink["kind"]; experimentId?: string; label: string }) {
  const queryClient = useQueryClient();
  const [made, setMade] = useState<ShareLink | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState("");
  const create = useMutation({
    mutationFn: () =>
      api<ShareLink>(`/api/v1/projects/${projectId}/share-links`, {
        method: "POST",
        body: JSON.stringify({ kind, experiment_id: experimentId ?? null }),
      }),
    onSuccess: (link) => {
      setError("");
      setCopied(false);
      setMade(link);
      void queryClient.invalidateQueries({ queryKey: ["share-links", projectId] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not make the link"),
  });
  const url = made?.token ? shareUrl(window.location.origin, made.token) : "";

  async function copy() {
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="grid gap-2">
      <div><Button type="button" variant="outline" disabled={create.isPending} onClick={() => create.mutate()}><Link2 aria-hidden />{label}</Button></div>
      {error ? <p role="alert" className="danger text-sm">{error}</p> : null}
      {made ? (
        <div className="share-once" role="group" aria-label="Share link">
          <label className="text-[13px] font-medium" htmlFor={`share-url-${made.id}`}>
            Read-only link
            <input id={`share-url-${made.id}`} className="mt-1.5 h-10 w-full rounded-lg border bg-[var(--surface)] px-3 text-sm" readOnly value={url}
              onFocus={(event) => event.currentTarget.select()} />
          </label>
          <div className="flex flex-wrap items-center gap-3">
            <Button type="button" variant="outline" onClick={() => void copy()}><Copy aria-hidden />Copy link</Button>
            <span className="muted text-sm" role="status">{copied ? "Copied." : ""}</span>
          </div>
          <p className="muted text-xs">
            Copy it now: it is shown once and cannot be shown again. Anyone with the link can read this without an account
            until {when(made.expires_at)}. It shows results only, and can be revoked in Settings.
          </p>
        </div>
      ) : null}
    </div>
  );
}

/** Every link made for the project, with a way to switch each one off. */
export function ShareLinkSettings({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const [error, setError] = useState("");
  const links = useQuery({
    queryKey: ["share-links", projectId],
    queryFn: () => api<{ links: ShareLink[] }>(`/api/v1/projects/${projectId}/share-links`),
  });
  const revoke = useMutation({
    mutationFn: (id: string) => api(`/api/v1/share-links/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      setError("");
      void queryClient.invalidateQueries({ queryKey: ["share-links", projectId] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not revoke the link"),
  });
  const rows = links.data?.links ?? [];
  return (
    <section className="panel grid gap-3 p-5" aria-label="Share links">
      <h2 className="flex items-center gap-1.5 text-sm font-medium">
        Share links
        <InfoTip label="About share links">
          <p>A share link opens one experiment result or the outcomes summary, read-only, for someone without an account.</p>
          <p>Make one from an experiment's result or from Outcomes.</p>
        </InfoTip>
      </h2>
      {error ? <p role="alert" className="danger text-sm">{error}</p> : null}
      {rows.length === 0 ? (
        <p className="muted text-sm">{links.isPending ? "Loading…" : "No links have been made."}</p>
      ) : (
        <ul className="grid gap-2">
          {rows.map((link) => (
            <li key={link.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--line)] pb-2 text-sm last:border-b-0 last:pb-0">
              <span className="min-w-0">
                {link.kind === "outcomes" ? "Outcomes summary" : `Experiment: ${link.experiment_name ?? "removed"}`}
                <span className="muted block text-xs">
                  Made {when(link.created_at)} ·{" "}
                  {link.state === "active" ? `expires ${when(link.expires_at)}` : link.state === "expired" ? `expired ${when(link.expires_at)}` : `revoked ${when(link.revoked_at ?? link.expires_at)}`}
                  {" · "}opened {link.opened_count} time{link.opened_count === 1 ? "" : "s"}
                </span>
              </span>
              {link.state === "active" ? (
                <Button type="button" variant="destructive" size="sm" disabled={revoke.isPending} onClick={() => revoke.mutate(link.id)}
                  aria-label={`Revoke the link to ${link.kind === "outcomes" ? "the outcomes summary" : link.experiment_name ?? "an experiment"}`}><Unlink aria-hidden />
                  Revoke
                </Button>
              ) : (
                <Badge>{link.state === "expired" ? "Expired" : "Revoked"}</Badge>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
