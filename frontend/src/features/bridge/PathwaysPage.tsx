import { Plus, RefreshCw } from "lucide-react";
import { Bar } from "@/components/widgets";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import { api, ApiError } from "@/api/client";
import { Select } from "@/components/Select";
import { GAP_HINT, GAP_LABEL, evidenceText, type GapType, type PathwayRow, type PathwaysOverview } from "@/features/bridge/types";
import type { Offering } from "@/features/discover/types";
import { percent } from "@/features/experiments/types";
import { PageHeading } from "@/components/sections";
import { Button } from "@/components/Button";
import { InfoTip, Tooltip } from "@/components/Tooltip";
import { ModalLink } from "@/components/ModalLink";
import { SETTINGS_PARAM, SettingsDialog } from "@/features/projects/SettingsDialog";

type Shown = "open" | "dismissed";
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
      api(`/api/v1/questions/${question}`, { method: "PATCH", body: JSON.stringify({ need_id: need }) }),
    onSuccess: () => {
      setError("");
      rebuild.mutate();
      void queryClient.invalidateQueries({ queryKey: ["questions", projectId] });
    },
    onError: fail("Could not set the need"),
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
  const needOptions = (data?.needs ?? []).map((n) => ({ value: n.id, label: n.text }));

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
              <table className="result-table" data-num="3 4 5">
                <thead>
                  <tr>
                    <th scope="col">Need and offering</th>
                    <th scope="col"><span className="inline-flex items-center gap-1">Gap<InfoTip label="About the gap"><p>Where you fall out of the answer.</p>{GAPS.map((gap) => <p key={gap}><strong className="font-medium">{GAP_LABEL[gap]}:</strong> {GAP_HINT[gap]}</p>)}</InfoTip></span></th>
                    <th scope="col"><span className="inline-flex items-center gap-1">Relevance<InfoTip label="About relevance"><p>How alike the need and the offering's description are.</p></InfoTip></span></th>
                    <th scope="col"><span className="inline-flex items-center gap-1">Openness<InfoTip label="About openness"><p>The share of these answers in which no competitor was named or cited.</p><p>Empty until the project has a competitor.</p></InfoTip></span></th>
                    <th scope="col"><span className="inline-flex items-center gap-1">Reach<InfoTip label="About reach"><p>Other questions, counted once per engine, where the engine ran the same searches or cited the same pages.</p><p>A fix here may help them too. 0 means nothing is shared.</p></InfoTip></span></th>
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
                Questions with no need ({data.unassigned_questions.length})
                <InfoTip label="About questions with no need">
                  <p>A question joins a pathway through the need it expresses.</p>
                  <p>Questions written in Discover already have one; say which need the others express.</p>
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
            {data.unassigned_questions.length === 0 ? (
              <p className="muted text-sm">Every accepted question has a need.</p>
            ) : (
              <ul className="grid gap-2">
                {data.unassigned_questions.map((question) => (
                  <li key={question.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--line)] pb-2 last:border-b-0 last:pb-0">
                    <Link className="min-w-0 text-sm hover:underline" to={`/projects/${projectId}/questions/${question.id}`}>{question.text}</Link>
                    {needOptions.length ? (
                      <label className="flex items-center gap-2 text-[13px]" htmlFor={`need-select-${question.id}`}>
                        <span className="sr-only">Need for: {question.text}</span>
                        <Select id={`need-select-${question.id}`} value="" options={needOptions} placeholder="Choose its need"
                          onChange={(need) => assign.mutate({ question: question.id, need })} />
                      </label>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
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
