import { momentText } from "@/lib/dates";
import { unifiedMergeView } from "@codemirror/merge";
import { EditorView } from "@codemirror/view";
import { useQuery } from "@tanstack/react-query";
import CodeMirror from "@uiw/react-codemirror";
import { api } from "@/api/client";

type Activity = Record<string, { runs: number; last_fired_at: string | null }>;

export function useRuleActivity(worldId: string | null) {
  return useQuery({
    queryKey: ["rule-activity", worldId],
    enabled: Boolean(worldId),
    queryFn: () => api<{ rules: Activity }>(`/api/v1/worlds/${worldId}/rule-activity`),
  });
}

/** How often this version of a rule fired. An edited rule starts again at zero. */
export function Fired({ id, activity }: { id: string; activity: Activity | undefined }) {
  if (!activity) return null;
  const found = activity[id];
  if (!found) return <p className="muted text-xs">Has not fired yet in this version.</p>;
  const when = found.last_fired_at
    ? momentText(found.last_fired_at)
    : "";
  return (
    <p className="text-xs" style={{ color: "var(--success)" }}>
      Fired in {found.runs} run{found.runs === 1 ? "" : "s"}{when ? `, last on ${when}` : ""}.
    </p>
  );
}

type PatchResult = { result: { before: string | null; after: string; created_at: string } | null };

/** What a page patch last produced, as a diff against the page text it started from. */
export function PatchBeforeAfter({ worldId, patchId }: { worldId: string; patchId: string }) {
  const result = useQuery({
    queryKey: ["page-patch-result", worldId, patchId],
    queryFn: () => api<PatchResult>(`/api/v1/worlds/${worldId}/page-patches/${patchId}/result`),
  });
  if (result.isPending) return <p className="muted text-sm">Loading…</p>;
  const found = result.data?.result;
  if (!found) {
    return (
      <p className="muted text-sm">
        No run has opened this page with this version of the patch yet. The patch is applied the first time a run opens the page.
      </p>
    );
  }
  const extensions = [EditorView.lineWrapping];
  if (found.before !== null) {
    extensions.push(unifiedMergeView({ original: found.before, mergeControls: false, highlightChanges: true }));
  }
  return (
    <div className="grid gap-2">
      <p className="muted text-xs">
        {found.before !== null
          ? "Removed text is struck out and added text is highlighted. This is what the model read."
          : "The page has changed since, so only the patched text the model read is shown."}
      </p>
      <CodeMirror
        value={found.after}
        editable={false}
        readOnly
        basicSetup={{ lineNumbers: false, foldGutter: false, highlightActiveLine: false }}
        maxHeight="360px"
        extensions={extensions}
        aria-label="Patched page text"
      />
    </div>
  );
}
