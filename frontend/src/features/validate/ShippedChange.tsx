import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Rocket, Undo2, X } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import { api, ApiError } from "@/api/client";
import { Button, buttonVariants } from "@/components/Button";
import { Dialog, DialogClose, DialogTitle } from "@/components/Dialog";
import { coverageText, dayText, type OutcomeDetail, type Tracking } from "@/features/validate/types";
import { useUrlModal } from "@/lib/urlModal";

const INPUT = "mt-1.5 h-10 w-full rounded-lg border bg-[var(--surface)] px-3 text-sm";
const today = () => new Date().toISOString().slice(0, 10);

/** The address parameter that opens the record dialog: ?record=<experiment id>. */
export const RECORD_PARAM = "record";

/** The page that changed, the day it went live and a note; with a correction or a withdrawal once a record exists. */
export function ChangeFields({ data, onDone, onCancel }: { data: OutcomeDetail; onDone: (message: string) => void; onCancel?: () => void }) {
  const current = data.shipped_change;
  const experimentId = data.experiment.id;
  const [url, setUrl] = useState(current?.url ?? data.experiment.target_pages[0] ?? "");
  const [appliedOn, setAppliedOn] = useState(current?.applied_on?.slice(0, 10) ?? today());
  const [note, setNote] = useState("");
  const [error, setError] = useState("");

  const valid = /^\d{4}-\d{2}-\d{2}$/.test(appliedOn);
  const tracking = useQuery({
    queryKey: ["tracking", experimentId, appliedOn],
    queryFn: () => api<Tracking>(`/api/v1/experiments/${experimentId}/tracking?applied_on=${appliedOn}`),
    enabled: valid,
  });
  const fail = (fallback: string) => (err: unknown) => setError(err instanceof ApiError ? err.message : fallback);
  const record = useMutation({
    mutationFn: () =>
      api(`/api/v1/experiments/${experimentId}/shipped-changes`, {
        method: "POST",
        body: JSON.stringify({ url: url.trim(), applied_on: appliedOn, note: note.trim() }),
      }),
    onSuccess: () => onDone("Recorded."),
    onError: fail("Could not record the change"),
  });
  const withdraw = useMutation({
    mutationFn: () =>
      api(`/api/v1/experiments/${experimentId}/shipped-changes/withdraw`, { method: "POST", body: JSON.stringify({ note: note.trim() }) }),
    onSuccess: () => onDone("Withdrawn."),
    onError: fail("Could not withdraw the record"),
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    record.mutate();
  }

  return (
    <>
      {error ? <p role="alert" className="danger text-sm">{error}</p> : null}
    <form className="grid gap-3" onSubmit={onSubmit} aria-label="Record shipped change">
      <div className="grid gap-3 sm:grid-cols-[1fr_auto]">
        <label className="text-[13px] font-medium" htmlFor="change-url">
          Page that changed
          <input id="change-url" type="url" inputMode="url" className={INPUT} value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://example.com/guide" />
        </label>
        <label className="text-[13px] font-medium" htmlFor="change-date">
          Day it went live (UTC)
          <input id="change-date" type="date" className={INPUT} value={appliedOn} max={today()} onChange={(e) => setAppliedOn(e.target.value)} />
        </label>
      </div>
      <label className="text-[13px] font-medium" htmlFor="change-note">
        Note (optional)
        <input id="change-note" className={INPUT} value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} />
      </label>
      {tracking.data ? (
        <div className="text-sm" role="status" aria-label="Live answers before this day">
          {tracking.data.targets.length === 0 ? (
            <p className="notice">
              No engine has answered these questions in the {tracking.data.before_days} days before {dayText(tracking.data.applied_on)},
              so a change dated here cannot be graded.
            </p>
          ) : (
            <ul className="grid gap-1">
              {tracking.data.targets.map((target) => (
                <li key={target.key}><span className="font-medium">{target.engine}:</span> {coverageText(target.coverage, tracking.data.before_days)}</li>
              ))}
            </ul>
          )}
          <p className="muted mt-1 text-xs">The first checkpoint would fall on {dayText(tracking.data.first_checkpoint_on)}.</p>
        </div>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="default" disabled={!url.trim() || !valid || record.isPending}><Rocket aria-hidden />
          {current ? "Record a correction" : "Record shipped change"}
        </Button>
        {current ? (
          <Button type="button" variant="outline" disabled={withdraw.isPending} onClick={() => withdraw.mutate()}><Undo2 aria-hidden />Withdraw the record</Button>
        ) : null}
        {onCancel ? <Button type="button" variant="secondary" onClick={onCancel}><X aria-hidden />Cancel</Button> : null}
      </div>
      {current ? (
        <p className="muted text-xs">
          A correction or a withdrawal starts the checkpoints again from the new day. The grades already made stay in the history.
        </p>
      ) : null}
    </form>
    </>
  );
}

/** Records the shipped change without leaving the page it was asked from. Mount once per page;
 *  open it with <ModalLink name={RECORD_PARAM} value={experimentId}>. */
export function RecordChangeDialog({ projectId }: { projectId: string }) {
  const { value: experimentId, close } = useUrlModal(RECORD_PARAM);
  const queryClient = useQueryClient();
  const outcome = useQuery({
    queryKey: ["outcome", experimentId],
    queryFn: () => api<OutcomeDetail>(`/api/v1/experiments/${experimentId}/outcome`),
    enabled: Boolean(experimentId),
    retry: false,
  });
  function done() {
    for (const key of [["outcome", experimentId], ["outcomes", projectId], ["home", projectId], ["experiment", experimentId]]) {
      void queryClient.invalidateQueries({ queryKey: key });
    }
    close();
  }
  return (
    <Dialog open={Boolean(experimentId)} onClose={close} labelledBy="record-change-title" className="grid max-w-[560px] gap-4 p-6">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <DialogTitle id="record-change-title" className="text-xl font-medium tracking-[-0.02em]">
            {outcome.data?.shipped_change ? "Correct the shipped change" : "Record the shipped change"}
          </DialogTitle>
          {outcome.data ? <p className="muted truncate text-sm">{outcome.data.experiment.name}</p> : null}
        </div>
        <DialogClose className={buttonVariants({ variant: "ghost", size: "icon-sm", className: "icon-plain" })} aria-label="Close"><X aria-hidden /></DialogClose>
      </div>
      <p className="muted text-sm">
        Say which page changed on your site and the day it went live. Checkpoints are then counted from that day, and a rise can be graded as verified.
      </p>
      {outcome.isError ? (
        <p role="alert" className="danger text-sm">
          This outcome could not be loaded. <Link className="link" to={`/projects/${projectId}/outcomes/${experimentId}`}>Open the outcome</Link>
        </p>
      ) : outcome.data ? (
        <ChangeFields data={outcome.data} onDone={done} onCancel={close} />
      ) : (
        <p className="muted text-sm">Loading…</p>
      )}
    </Dialog>
  );
}
