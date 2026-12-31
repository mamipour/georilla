import { Check, Loader2, Plus, RefreshCw, Sparkles } from "lucide-react";
import { Bar } from "@/components/widgets";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import { api, ApiError } from "@/api/client";
import { Select } from "@/components/Select";
import { GAP_HINT, GAP_LABEL, evidenceText, type GapType, type LooseQuestion, type PathwayRow, type PathwaysOverview } from "@/features/bridge/types";
import type { Offering } from "@/features/discover/types";
import { percent } from "@/features/experiments/types";
import { PageHeading } from "@/components/sections";
import { Button } from "@/components/Button";
import { InfoTip, Tooltip } from "@/components/Tooltip";
import { ModalLink } from "@/components/ModalLink";
import { SETTINGS_PARAM, SettingsDialog } from "@/features/projects/SettingsDialog";

type Shown = "open" | "dismissed";
/** The choice that says a question expresses no need. */
const NO_NEED = "none";
const MATCH_FAILURE: Record<string, string> = {
  model_not_configured: "no model API key is set on the server",
  provider_auth: "the model provider rejected the API key",
  provider_rate_limit: "the model provider's rate limit was reached",
  provider_timeout: "the model took too long",
  provider_unreachable: "the model provider could not be reached",
  interrupted: "the worker stopped before it finished",
};
/** In the order an answer is built: page, search, citation. */
const GAPS: GapType[] = ["no_page", "not_retrieved", "retrieved_not_cited"];

export function PathwaysPage() {
  const { projectId = "" } = useParams();
  const queryClient = useQueryClient();
  const [shown, setShown] = useState<Shown>("open");
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);
  const [needText, setNeedText] = useState("");
  const [needOffering, setNeedOffering] = useState("");

  const overview = useQuery({
    queryKey: ["pathways", projectId],
    queryFn: () => api<PathwaysOverview>(`/api/v1/projects/${projectId}/pathways`),
    // While needs are being proposed, look again every two seconds.
    refetchInterval: (query) => (["queued", "running"].includes(query.state.data?.need_suggestions.job?.status ?? "") ? 2000 : false),
  });
  const offerings = useQuery({
    queryKey: ["offerings", projectId],
    queryFn: () => api<{ offerings: Offering[] }>(`/api/v1/projects/${projectId}/offerings`),
  });

  const refresh = () => queryClient.invalidateQueries({ queryKey: ["pathways", projectId] });
  const fail = (fallback: string) => (err: unknown) => setError(err instanceof ApiError ? err.message : fallback);

  const rebuild = useMutation({
    mutationFn: () => api(`/api/v1/projects/${projectId}/pathways/rebuild`, { method: "POST" }),
    onSuccess: () => {
      setError("");
      void refresh();
    },
    onError: fail("Could not update the pathways"),
  });
  // The list is rebuilt from stored observations, with no model call, whenever it has fallen behind them.
  const rebuiltFor = useRef("");
  useEffect(() => {
    if (overview.data?.stale && rebuiltFor.current !== projectId && !rebuild.isPending) {
      rebuiltFor.current = projectId;
      rebuild.mutate();
    }
  }, [overview.data?.stale, projectId, rebuild]);

  const assign = useMutation({
    mutationFn: ({ question, need }: { question: string; need: string }) =>
      api(`/api/v1/questions/${question}`, { method: "PATCH", body: JSON.stringify({ need_id: need === NO_NEED ? null : need }) }),
    onSuccess: () => {
      setError("");
      rebuild.mutate();
      void queryClient.invalidateQueries({ queryKey: ["questions", projectId] });
    },
    onError: fail("Could not set the need"),
  });
  // Accept the needs a model proposed: one question's, or every one on show. Never one that is not on the page.
  const accept = useMutation({
    mutationFn: (questionIds: string[]) =>
      api(`/api/v1/projects/${projectId}/needs/accept`, { method: "POST", body: JSON.stringify({ question_ids: questionIds }) }),
    onSuccess: () => {
      setError("");
      rebuild.mutate();
      void queryClient.invalidateQueries({ queryKey: ["questions", projectId] });
      void queryClient.invalidateQueries({ queryKey: ["needs", projectId] });
    },
    onError: fail("Could not accept the needs"),
  });
  const suggest = useMutation({
    mutationFn: () => api(`/api/v1/projects/${projectId}/needs/suggest`, { method: "POST" }),
    onSuccess: () => {
      setError("");
      void refresh();
    },
    onError: fail("Could not start"),
  });
  const addNeed = useMutation({
    mutationFn: () =>
      api(`/api/v1/projects/${projectId}/needs`, { method: "POST", body: JSON.stringify({ text: needText, offering_id: needOffering }) }),
    onSuccess: () => {
      setError("");
      setNeedText("");
      setAdding(false);
      void refresh();
      void queryClient.invalidateQueries({ queryKey: ["needs", projectId] });
    },
    onError: fail("Could not add the need"),
  });

  const data = overview.data;
  const rows = (data?.pathways ?? []).filter((row) => row.status === shown);
  const dismissed = (data?.pathways ?? []).filter((row) => row.status === "dismissed").length;
  const offeringOptions = (offerings.data?.offerings ?? []).map((o) => ({ value: o.id, label: o.name }));
  const needs = data?.needs ?? [];
  // The needs nearest in meaning to the question open its list. They are a place to start, not an answer.
  const optionsFor = (question: LooseQuestion) => {
    const near = question.closest.flatMap((id) => needs.filter((n) => n.id === id));
    return [
      ...near.map((n) => ({ value: n.id, label: n.text, group: "Closest in meaning" })),
      ...needs.filter((n) => !question.closest.includes(n.id)).map((n) => ({ value: n.id, label: n.text, group: near.length ? "Other needs" : undefined })),
      { value: NO_NEED, label: "It expresses no need", group: "Or" },
    ];
  };
  const loose = data?.unassigned_questions ?? [];
  const open = loose.filter((question) => !question.no_need);
  const settled = loose.filter((question) => question.no_need);
  const proposed = open.filter((question) => question.suggested_need);
  const matching = data?.need_suggestions;
  const working = matching?.job?.status === "queued" || matching?.job?.status === "running";

  const looseRow = (question: LooseQuestion) => (
    <li key={question.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--line)] pb-2 last:border-b-0 last:pb-0">
      <span className="grid min-w-0 gap-0.5">
        <Link className="text-sm hover:underline" to={`/projects/${projectId}/questions/${question.id}`}>{question.text}</Link>
        {question.suggested_need ? (
          <span className="flex flex-wrap items-center gap-2 text-[13px]">
            <span className="muted">Suggested need: {question.suggested_need.text}</span>
            <Button type="button" variant="outline" size="sm" disabled={accept.isPending}
              aria-label={`Accept the suggested need for: ${question.text}`} onClick={() => accept.mutate([question.id])}>
              <Check aria-hidden />Accept
            </Button>
          </span>
        ) : question.no_fit ? (
          <span className="muted text-[13px]">The model found no need that fits. Choose one, add a need, or say it expresses none.</span>
        ) : null}
      </span>
      {needs.length ? (
        <Select id={`need-select-${question.id}`} label={`Need for: ${question.text}`} value={question.no_need ? NO_NEED : ""}
          options={optionsFor(question)} placeholder={question.suggested_need ? "Choose another" : "Choose its need"}
          onChange={(need) => assign.mutate({ question: question.id, need })} />
      ) : null}
    </li>
  );

  function onAddNeed(event: FormEvent) {
    event.preventDefault();
    addNeed.mutate();
  }

  return (
    <div className="page">
      <SettingsDialog projectId={projectId} />
      <div className="page-wide">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <PageHeading section="pathways">Pathways</PageHeading>
          <div className="flex items-center gap-3 text-sm">
            <span className="muted" role="status">
              {rebuild.isPending ? "Updating…" : data?.built_at ? `Built from observations of the last ${data.window_days} days` : ""}
            </span>
            <Button type="button" variant="outline" disabled={rebuild.isPending} onClick={() => rebuild.mutate()}><RefreshCw aria-hidden />Update</Button>
          </div>
        </div>
        <p className="muted max-w-[72ch] text-sm">
          A pathway is a customer need one of your offerings could answer, where a real AI engine answered a question
          about it without citing you. Each one says where you fell out of the answer and what to test.
        </p>
        {error ? <p role="alert" className="danger text-sm">{error}</p> : null}
        {overview.isPending ? <p className="muted text-sm">Loading…</p> : null}

        {data && !data.has_competitors ? (
          <p className="notice text-sm">
            Openness is empty until the project has at least one competitor.{" "}
            <ModalLink name={SETTINGS_PARAM} value="competitors" className="link">Add one in Settings</ModalLink>
          </p>
        ) : null}

        {data ? (
          <section className="panel overflow-x-auto p-4" aria-label="Pathways" tabIndex={0}>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="flex items-center gap-1.5 text-sm font-medium">
                {shown === "open" ? "Open" : "Dismissed"} ({rows.length})
                <InfoTip label="About the pathway list">
                  <p>Sorted by relevance × openness × how much a fix could touch: the pathway's own questions plus those under Reach, each counted once per engine.</p>
                  <p>A pathway that rests on one or two answers can change with the next observation.</p>
                </InfoTip>
              </h2>
              {dismissed ? (
                <div className="segmented" role="group" aria-label="Which pathways to show">
                  <button type="button" aria-pressed={shown === "open"} onClick={() => setShown("open")}>Open</button>
                  <button type="button" aria-pressed={shown === "dismissed"} onClick={() => setShown("dismissed")}>Dismissed {dismissed}</button>
                </div>
              ) : null}
            </div>
            {rows.length === 0 ? (
              <Empty data={data} projectId={projectId} shown={shown} />
            ) : (
              <table className="result-table" data-num="3 4 5 6">
                <thead>
                  <tr>
                    <th scope="col">Need and offering</th>
                    <th scope="col"><span className="inline-flex items-center gap-1">Gap<InfoTip label="About the gap"><p>Where you fall out of the answer.</p>{GAPS.map((gap) => <p key={gap}><strong className="font-medium">{GAP_LABEL[gap]}:</strong> {GAP_HINT[gap]}</p>)}</InfoTip></span></th>
                    <th scope="col"><span className="inline-flex items-center gap-1">Relevance<InfoTip label="About relevance"><p>How alike the need and the offering's description are.</p></InfoTip></span></th>
                    <th scope="col"><span className="inline-flex items-center gap-1">Openness<InfoTip label="About openness"><p>The share of these answers in which no competitor was named or cited.</p><p>Empty until the project has a competitor.</p></InfoTip></span></th>
                    <th scope="col"><span className="inline-flex items-center gap-1">Reach<InfoTip label="About reach"><p>Other questions, counted once per engine, where the engine ran the same searches or cited the same pages.</p><p>A fix here may help them too. 0 means nothing is shared.</p></InfoTip></span></th>
                    <th scope="col"><span className="inline-flex items-center gap-1">Other sites<InfoTip label="About other sites"><p>Sites the engines cited instead of you where a mention could be asked for or posted.</p><p>A mention there is another way into the same answers. Sites nothing has sorted yet are not counted: sort them on Sources.</p></InfoTip></span></th>
                    <th scope="col">Evidence</th>
                    <th scope="col">Tested</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => <Row key={row.id} row={row} projectId={projectId} />)}
                </tbody>
              </table>
            )}
          </section>
        ) : null}

        {data ? (
          <section className="panel grid gap-3 p-5" aria-label="Questions with no need">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="flex items-center gap-1.5 text-sm font-medium">
                Questions with no need ({open.length})
                <InfoTip label="About questions with no need">
                  <p>A question joins a pathway through the need it expresses.</p>
                  <p>Questions Discover writes for a need already have one. For the others a model can propose a need.</p>
                  <p>A proposed need counts for nothing until you accept it.</p>
                </InfoTip>
              </h2>
              <Button type="button" variant="outline" onClick={() => setAdding((open) => !open)} aria-expanded={adding}><Plus aria-hidden />Add a need</Button>
            </div>
            {adding ? (
              <form className="grid gap-3 rounded-lg border border-[var(--line)] p-3 sm:grid-cols-[1fr_auto_auto] sm:items-end" onSubmit={onAddNeed} aria-label="Add a need">
                <label className="text-[13px] font-medium" htmlFor="need-text">
                  The need, in the customer's words
                  <input id="need-text" className="mt-1.5 h-10 w-full rounded-lg border bg-[var(--surface)] px-3 text-sm" value={needText}
                    onChange={(e) => setNeedText(e.target.value)} placeholder="Keep a workshop quiet" />
                </label>
                <label className="grid gap-1.5 text-[13px] font-medium" htmlFor="need-offering">
                  Offering that answers it
                  <Select id="need-offering" value={needOffering} options={offeringOptions} onChange={setNeedOffering} placeholder="Choose an offering" />
                </label>
                <Button type="submit" variant="default" disabled={!needText.trim() || !needOffering || addNeed.isPending}><Plus aria-hidden />Add need</Button>
                {offeringOptions.length === 0 ? (
                  <p className="muted text-sm sm:col-span-3">
                    Say what you sell first, in <Link className="link" to={`/projects/${projectId}/discover`}>Discover</Link>.
                  </p>
                ) : null}
              </form>
            ) : null}
            {matching && (matching.waiting || working || matching.job?.status === "failed") && needs.length ? (
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2" aria-label="Suggest needs" role="group">
                {working ? (
                  <p className="flex items-center gap-2 text-sm" role="status">
                    <Loader2 aria-hidden size={16} className="shrink-0 animate-spin text-[var(--primary)]" />
                    <span>Working out which need each question expresses… <span className="muted">You can leave this page.</span></span>
                  </p>
                ) : matching.waiting ? (
                  <>
                    <p className="min-w-0 flex-1 basis-72 text-sm">
                      <span className="inline-flex items-center gap-1">
                        {matching.waiting} question{matching.waiting === 1 ? " has" : "s have"} no need proposed yet
                        <InfoTip label="About suggesting needs">
                          <p>A model reads each question beside your needs and proposes the one it expresses, or says none fits.</p>
                          <p>The count includes candidates still waiting in Discover: theirs is shown there.</p>
                          <p>Nothing is assigned. You accept or change each proposal here.</p>
                        </InfoTip>
                      </span>
                    </p>
                    <span className="muted text-sm">{matching.model_calls} model call{matching.model_calls === 1 ? "" : "s"} on {matching.model}</span>
                    <Button type="button" variant="outline" disabled={!matching.model_configured || suggest.isPending} onClick={() => suggest.mutate()}>
                      <Sparkles aria-hidden />Suggest needs
                    </Button>
                  </>
                ) : null}
                {!matching.model_configured && matching.waiting ? <p className="notice basis-full text-sm">Add a model API key on the server to suggest needs.</p> : null}
                {matching.job?.status === "failed" && !working ? (
                  <p className="notice basis-full text-sm">
                    The last try did not finish: {MATCH_FAILURE[matching.job.error ?? ""] ?? matching.job.error ?? "something went wrong"}.
                  </p>
                ) : null}
              </div>
            ) : null}
            {proposed.length > 1 ? (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--line)] p-3">
                <p className="text-sm">{proposed.length} questions have a suggested need. Read them below, then accept them together or one by one.</p>
                <Button type="button" variant="tinted" busy={accept.isPending} onClick={() => accept.mutate(proposed.map((question) => question.id))}>
                  <Check aria-hidden />Accept all {proposed.length} suggestions
                </Button>
              </div>
            ) : null}
            {open.length === 0 ? (
              <p className="muted text-sm">{settled.length ? "Every other accepted question has a need." : "Every accepted question has a need."}</p>
            ) : (
              <ul className="grid gap-2" aria-label="Questions to give a need">
                {open.map((question) => looseRow(question))}
              </ul>
            )}
            {settled.length ? (
              <>
                <h3 className="muted mt-1 text-[13px] font-medium">You said these express no need ({data.no_need_questions})</h3>
                <ul className="grid gap-2" aria-label="Questions that express no need">
                  {settled.map((question) => looseRow(question))}
                </ul>
              </>
            ) : null}
          </section>
        ) : null}
      </div>
    </div>
  );
}

function Row({ row, projectId }: { row: PathwayRow; projectId: string }) {
  return (
    <tr>
      <th scope="row" className="min-w-[260px] font-normal">
        <Link className="hover:underline" to={`/projects/${projectId}/pathways/${row.id}`}>{row.need.text}</Link>
        <span className="muted mt-1 block text-xs">Offering: {row.offering.name}</span>
      </th>
      <td><Tooltip content={GAP_HINT[row.gap_type]}><span className={`class-pill gap-${row.gap_type}`}>{GAP_LABEL[row.gap_type]}</span></Tooltip></td>
      <td><span className="rate rate-slim"><span className="rate-value">{percent(row.relevance)}</span><Bar value={row.relevance} /></span></td>
      <td>
        {row.openness === null
          ? <Tooltip content="Add a competitor in Settings to measure this"><span className="muted">–</span></Tooltip>
          : <span className="rate rate-slim"><span className="rate-value">{percent(row.openness)}</span><Bar value={row.openness} /></span>}
      </td>
      <td>{row.reach}</td>
      <td>{row.other_sites}</td>
      <td className="text-[13px]">{evidenceText(row)}</td>
      <td>{row.experiments ? `${row.experiments} experiment${row.experiments === 1 ? "" : "s"}` : <span className="muted">Not yet</span>}</td>
    </tr>
  );
}

/** Why the list is empty, and the one thing that would fill it. */
function Empty({ data, projectId, shown }: { data: PathwaysOverview; projectId: string; shown: Shown }) {
  if (shown === "dismissed") return <p className="muted text-sm">Nothing dismissed.</p>;
  const base = `/projects/${projectId}`;
  if (data.accepted_questions === 0) {
    return <p className="muted text-sm">No questions yet. <Link className="link" to={`${base}/discover`}>Find some in Discover</Link></p>;
  }
  if (data.needs.length === 0) {
    return (
      <p className="muted text-sm">
        No needs yet. <Link className="link" to={`${base}/discover`}>Discover</Link> writes them from your offerings, or add one below.
      </p>
    );
  }
  if (!data.needs.some((need) => need.questions > 0)) {
    return <p className="muted text-sm">No accepted question has a need yet. Accept need-based candidates in <Link className="link" to={`${base}/discover`}>Discover</Link>, or set a need below.</p>;
  }
  return (
    <p className="muted text-sm">
      No pathways in the last {data.window_days} days: either the questions that have a need were not observed, or every
      engine that answered them cited you. <Link className="link" to={`${base}/questions`}>Observe questions</Link>
    </p>
  );
}
