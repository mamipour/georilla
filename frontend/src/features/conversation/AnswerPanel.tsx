import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, X } from "lucide-react";
import { useMemo, type KeyboardEvent, type ReactNode } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router";
import { api } from "@/api/client";
import { Badge } from "@/components/Badge";
import { Button, buttonVariants } from "@/components/Button";
import { DialogClose, DialogTitle, Sheet } from "@/components/Dialog";
import { AnswerMarks, AnswerText, type AnswerMark } from "@/features/conversation/AnswerText";
import { fetchTrace, STATUS_LABEL } from "@/features/conversation/stream";
import { ObservationPanel } from "@/features/observe/ObservationPanel";
import type { RunObservation } from "@/features/observe/types";

/** One answer the panel can show, in the order the page lists them. */
export type AnswerRef = { id: string; label: string };

type Conversation = { id: string; model: string; latest_run_id?: string | null; engine_target?: string | null };
type Message = { id: string; role: string; content: string; status: string; run_id: string | null };

const PARAM = "answer";

function withAnswer(search: string, id: string | null) {
  const params = new URLSearchParams(search);
  if (id) params.set(PARAM, id);
  else params.delete(PARAM);
  const text = params.toString();
  return text ? `?${text}` : "";
}

/** Opens one answer in the side panel. The address gets ?answer=…, so Back closes the panel and the
 *  link can be shared; a middle click still opens it in a new tab. */
export function AnswerLink({ id, className, children, ...props }: { id: string; className?: string; children: ReactNode; "aria-label"?: string }) {
  const location = useLocation();
  return (
    <Link className={className} to={{ search: withAnswer(location.search, id) }} state={{ answerPanel: true }} preventScrollReset {...props}>
      {children}
    </Link>
  );
}

/** The answer named in ?answer=…, read beside the list it came from. ← and → step through the list. */
export function AnswerPanel({ projectId, answers }: { projectId: string; answers: AnswerRef[] }) {
  const [params] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const id = params.get(PARAM);
  const index = answers.findIndex((answer) => answer.id === id);
  const previous = index > 0 ? answers[index - 1] : null;
  const next = index >= 0 && index < answers.length - 1 ? answers[index + 1] : null;

  const go = (target: AnswerRef) =>
    navigate({ search: withAnswer(location.search, target.id) }, { replace: true, state: location.state, preventScrollReset: true });
  const close = () => {
    // Opened from a link on this page: step back, so Back afterwards does not reopen it.
    if ((location.state as { answerPanel?: boolean } | null)?.answerPanel) navigate(-1);
    else navigate({ search: withAnswer(location.search, null) }, { replace: true, preventScrollReset: true });
  };
  function onKeyDown(event: KeyboardEvent) {
    if (event.target instanceof HTMLInputElement || event.target instanceof HTMLTextAreaElement) return;
    if (event.key === "ArrowLeft" && previous) { event.preventDefault(); go(previous); }
    if (event.key === "ArrowRight" && next) { event.preventDefault(); go(next); }
  }

  return (
    <Sheet open={Boolean(id)} onClose={close} labelledBy="answer-panel-title" onKeyDown={onKeyDown}>
      <div className="flex items-start gap-2 border-b px-5 py-4">
        <div className="min-w-0 flex-1">
          <DialogTitle id="answer-panel-title" className="text-base font-medium">{index >= 0 ? answers[index].label : "Answer"}</DialogTitle>
          {answers.length > 1 && index >= 0 ? (
            <p className="muted text-xs">{index + 1} of {answers.length} · ← and → move between answers</p>
          ) : null}
        </div>
        {answers.length > 1 ? (
          <>
            <Button type="button" variant="ghost" size="icon-sm" aria-label="Previous answer" disabled={!previous} onClick={() => previous && go(previous)}><ChevronLeft aria-hidden /></Button>
            <Button type="button" variant="ghost" size="icon-sm" aria-label="Next answer" disabled={!next} onClick={() => next && go(next)}><ChevronRight aria-hidden /></Button>
          </>
        ) : null}
        <DialogClose className={buttonVariants({ variant: "ghost", size: "icon-sm", className: "icon-plain" })} aria-label="Close"><X aria-hidden /></DialogClose>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4" role="region" aria-label="Answer" tabIndex={0}>
        {id ? <AnswerBody key={id} id={id} /> : null}
      </div>
      {id ? (
        <div className="border-t px-5 py-3">
          <Link className="link text-sm" to={`/projects/${projectId}/conversations/${id}`}>Open the full conversation</Link>
        </div>
      ) : null}
    </Sheet>
  );
}

function AnswerBody({ id }: { id: string }) {
  const conversation = useQuery({
    queryKey: ["conversation", id],
    queryFn: () => api<Conversation>(`/api/v1/conversations/${id}`),
  });
  const messages = useQuery({
    queryKey: ["answer-messages", id],
    queryFn: () => api<{ messages: Message[] }>(`/api/v1/conversations/${id}/messages?after=0&limit=100`),
  });
  const list = messages.data?.messages ?? [];
  const question = list.find((message) => message.role === "user");
  const answer = [...list].reverse().find((message) => message.role === "assistant");
  const runId = answer?.run_id ?? "";
  const trace = useQuery({ queryKey: ["trace", runId], enabled: Boolean(runId), queryFn: () => fetchTrace(runId) });

  const conv = conversation.data;
  const live = Boolean(conv?.engine_target);
  const observedRun = live ? conv?.latest_run_id : null;
  const observation = useQuery({
    queryKey: ["run-observation", observedRun],
    queryFn: () => api<RunObservation>(`/api/v1/runs/${observedRun}/observation`),
    enabled: Boolean(observedRun),
  });
  const marks = useMemo<AnswerMark[]>(
    () => (observation.data?.mentions ?? []).flatMap((mention) => mention.names.map((name) => ({ name, kind: mention.kind }))),
    [observation.data],
  );

  if (conversation.isError || messages.isError) return <p role="alert" className="danger text-sm">This answer could not be loaded.</p>;
  if (!conv || !messages.data) return <p className="muted text-sm">Loading…</p>;

  return (
    <AnswerMarks.Provider value={marks}>
      <div className="grid gap-4">
        <p className="flex flex-wrap items-center gap-2 text-xs">
          {live ? <Badge tone="success">Live</Badge> : <Badge kind="simulated">Simulated</Badge>}
          <span className="muted">{live ? conv.engine_target : conv.model}</span>
        </p>
        {question ? <p className="text-sm"><span className="muted">Asked: </span>{question.content}</p> : null}
        {answer?.content ? <AnswerText text={answer.content} sources={trace.data?.sources} /> : <p className="muted text-sm">This run wrote no answer.</p>}
        {answer && answer.status !== "completed" && answer.status !== "pending" ? (
          <p className="notice">{STATUS_LABEL[answer.status] ?? answer.status}. Partial results above are kept.</p>
        ) : null}
        {observation.data ? <ObservationPanel observation={observation.data} /> : null}
      </div>
    </AnswerMarks.Provider>
  );
}
