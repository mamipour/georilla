import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { api, ApiError } from "@/api/client";
import { Flag, FlaskConical, PenLine, Target, Waypoints } from "lucide-react";
import { Select } from "@/components/Select";
import { Bar, StatCard } from "@/components/widgets";
import {
  GAP_HINT, GAP_LABEL, GAP_TEST, MENTION, MENTION_LABEL, MENTION_TEST, engineName, rewriteText, uncitedText,
  type EngineAnswers, type EngineEvidence, type FromPathway, type GapType, type Opened, type OtherPage, type PathwayDetail, type PathwayEdge,
} from "@/features/bridge/types";
import { REACH_HINT, REACH_LABEL, reachText } from "@/features/changes/goals";
import { AnswerLink, AnswerPanel } from "@/features/conversation/AnswerPanel";
import { percent, STATUS_WORD, verdictLabel, type Experiment, type Verdict, type World } from "@/features/experiments/types";
import { whoseText } from "@/features/observe/types";
import { Button } from "@/components/Button";
import { InfoTip, Tooltip } from "@/components/Tooltip";

const BASIS: Record<string, string> = {
  generated: "Written for this need",
  assigned: "You set this need",
  suggested: "A model proposed this need and you accepted it",
  inherited: "Mined from a question with this need",
};
const PAGE_FROM: Record<string, string> = {
  this_engine: "It was in this engine's search results.",
  other_engine: "Another engine found it for the same question.",
  offering: "You listed it on the offering.",
};

export function PathwayPage() {
  const { projectId = "", pathwayId = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [intervention, setIntervention] = useState<GapType | typeof MENTION | "">("");
  const [mentionUrl, setMentionUrl] = useState("");
  const [error, setError] = useState("");

  const [rewriteWorld, setRewriteWorld] = useState("");
  const pathway = useQuery({
    queryKey: ["pathway", pathwayId],
    queryFn: () => api<PathwayDetail>(`/api/v1/pathways/${pathwayId}`),
    // While a rewrite is being drafted, look again every two seconds.
    refetchInterval: (query) => (query.state.data?.rewrites.some((r) => r.status === "queued" || r.status === "running") ? 2000 : false),
  });
  const worlds = useQuery({
    queryKey: ["worlds", projectId],
    queryFn: () => api<{ worlds: World[] }>(`/api/v1/projects/${projectId}/worlds`),
  });
  const data = pathway.data;
  useEffect(() => {
    if (data && !intervention) setIntervention(data.gap_type);
  }, [data, intervention]);

  const fail = (fallback: string) => (err: unknown) => setError(err instanceof ApiError ? err.message : fallback);
  const setStatus = useMutation({
    mutationFn: (status: "open" | "dismissed") =>
      api<PathwayDetail>(`/api/v1/pathways/${pathwayId}`, { method: "PATCH", body: JSON.stringify({ status }) }),
    onSuccess: (next) => {
      setError("");
      queryClient.setQueryData(["pathway", pathwayId], next);
      void queryClient.invalidateQueries({ queryKey: ["pathways", projectId] });
    },
    onError: fail("Could not change the pathway"),
  });
  const open = useMutation({
    mutationFn: (url: string | null) =>
      api<Opened>(`/api/v1/pathways/${pathwayId}/simulate`, { method: "POST", body: JSON.stringify({ intervention: intervention || null, url }) }),
    onSuccess: (opened) => {
      void queryClient.invalidateQueries({ queryKey: ["worlds", projectId] });
      const state: FromPathway = { pathway: opened, need: data?.need.text ?? "", offering: data?.offering.name ?? "" };
      navigate(`/projects/${projectId}/experiments/new`, { state });
    },
    onError: fail("Could not open the pathway in Simulate"),
  });

  const draft = useMutation({
    mutationFn: (world: string) =>
      api(`/api/v1/pathways/${pathwayId}/rewrites`, { method: "POST", body: JSON.stringify({ world_id: world }) }),
    onSuccess: () => {
      setError("");
      void queryClient.invalidateQueries({ queryKey: ["pathway", pathwayId] });
    },
    onError: fail("Could not start the rewrite"),
  });

  if (pathway.isPending) return <div className="page"><p className="muted text-sm">Loading…</p></div>;
  if (!data) return <div className="page"><p role="alert" className="danger text-sm">This pathway could not be loaded.</p></div>;

  const detail = data.detail;
  const hasPage = detail.questions.some((q) => q.engines.some((e) => e.page_url));
  const others = data.other_pages ?? [];
  const choices: { value: string; label: string }[] = (["no_page", "not_retrieved", "retrieved_not_cited"] as GapType[])
    .filter((gap) => gap === "no_page" || hasPage)
    .map((gap) => ({ value: gap, label: gap === data.gap_type ? `${GAP_LABEL[gap]} (what the evidence shows)` : GAP_LABEL[gap] }));
  // A mention is not a gap: it is another way into the same answers, offered when the engines cited someone else.
  if (others.length) choices.push({ value: MENTION, label: MENTION_LABEL });
  const chosen = intervention || data.gap_type;
  const mention = chosen === MENTION;
  const mentionPage = others.find((page) => page.url === mentionUrl) ?? others[0] ?? null;
  const opened = (worlds.data?.worlds ?? []).filter((world) => data.world_ids.includes(world.id));
  const world = rewriteWorld || opened[opened.length - 1]?.id || "";
  const drafting = data.rewrites.some((r) => r.status === "queued" || r.status === "running");
  const answers = data.answers ?? [];
  const pageUrl = detail.page_url ?? detail.questions.flatMap((q) => q.engines).find((e) => e.page_url)?.page_url ?? null;

  return (
    <div className="page">
      <div className="page-wide">
        <Link className="link text-sm" to={`/projects/${projectId}/pathways`}>All pathways</Link>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h1 className="page-title">{data.need.text}</h1>
            <p className="muted mt-1 text-sm">
              Offering:{" "}
              <Tooltip content={detail.link === "generated" ? "The need was written from this offering in Discover." : "You linked this need to the offering."}>
                <span>{data.offering.name}</span>
              </Tooltip>
            </p>
          </div>
          <Button type="button" variant="outline" disabled={setStatus.isPending} onClick={() => setStatus.mutate(data.status === "open" ? "dismissed" : "open")}>
            {data.status === "open" ? "Dismiss" : "Reopen"}
          </Button>
        </div>
        {error ? <p role="alert" className="danger text-sm">{error}</p> : null}
        {!data.active ? (
          <p className="notice text-sm">The latest observations no longer support this pathway: every engine that answered its questions cited you, or the questions were not observed recently.</p>
        ) : null}

        <dl className="home-counts" aria-label="Scores">
          <StatCard icon={Target} label="Relevance" value={percent(data.relevance)} note="How alike the need and the offering's description are">
            <Bar value={data.relevance} />
          </StatCard>
          <StatCard
            icon={Flag} label="Openness"
            value={data.openness === null ? "–" : percent(data.openness)}
            note={data.openness === null ? "Needs at least one competitor in Settings" : `Share of the ${detail.runs} answer${detail.runs === 1 ? "" : "s"} with no competitor named or cited`}
          >
            {data.openness === null ? null : <Bar value={data.openness} />}
          </StatCard>
          <StatCard
            icon={Waypoints} label="Reach" value={String(data.reach)}
            note={data.reach ? "Other questions that share its searches or cited pages" : "No other question shares its searches or cited pages"}
            info={
              <InfoTip label="About reach">
                <p>Other questions, counted once per engine, where the engine ran the same searches or cited the same pages.</p>
                <p>A fix here may help them too. 0 means nothing is shared.</p>
              </InfoTip>
            }
          />
        </dl>
        {detail.runs < 3 ? (
          <p className="notice text-sm">
            This rests on {detail.runs} answer{detail.runs === 1 ? "" : "s"}. Observe the question{detail.questions.length === 1 ? "" : "s"} a few more times before reading much into it.
          </p>
        ) : null}

        <section className="panel grid gap-4 p-5" aria-label="What the engines did">
          <div>
            <h2 className="text-base font-medium">What the engines did</h2>
            <p className="muted text-sm">
              <span className={`class-pill gap-${data.gap_type}`}>{GAP_LABEL[data.gap_type]}</span> {GAP_HINT[data.gap_type]}
            </p>
          </div>
          <ul className="grid gap-4">
            {detail.questions.map((question) => (
              <li key={question.id} className="grid gap-2 border-t border-[var(--line)] pt-3 first:border-t-0 first:pt-0">
                <p className="text-sm">
                  <Link className="font-medium hover:underline" to={`/projects/${projectId}/questions/${question.id}`}>{question.text}</Link>{" "}
                  <span className="class-pill">{BASIS[question.basis] ?? question.basis}</span>
                </p>
                {question.engines.map((engine) => (
                  <Engine
                    key={engine.target} engine={engine}
                    edges={data.edges.filter((e) => e.question_id === question.id && e.target === engine.target)}
                    answers={answers.find((a) => a.question_id === question.id && a.target === engine.target)}
                    questionPage={`/projects/${projectId}/questions/${question.id}`}
                  />
                ))}
                {detail.cited_elsewhere.filter((c) => c.question_id === question.id).map((c) => (
                  <p key={c.target} className="muted text-[13px]">{uncitedText(c)} to the same question.</p>
                ))}
              </li>
            ))}
          </ul>
          {detail.waiting_questions ? (
            <p className="muted text-sm">
              {detail.waiting_questions} more question{detail.waiting_questions === 1 ? "" : "s"} for this need {detail.waiting_questions === 1 ? "has" : "have"} not been observed.{" "}
              <Link className="link" to={`/projects/${projectId}/questions`}>Observe questions</Link>
            </p>
          ) : null}
        </section>

        {others.length ? <OtherSites pages={others} total={data.other_pages_total} sites={data.other_sites} projectId={projectId} questions={detail.questions.length} /> : null}

        <section className="panel grid gap-3 p-5" aria-label="Test it">
          <h2 className="flex items-center gap-1.5 text-base font-medium">
            Test it in Simulate
            <InfoTip label="About testing in Simulate">
              <p>This drafts the change for you and opens a new experiment with this pathway's question{detail.questions.length === 1 ? "" : "s"} selected.</p>
              <p>No model is called and nothing runs until you start the experiment.</p>
            </InfoTip>
          </h2>
          <div className="grid gap-3 sm:grid-cols-[auto_1fr] sm:items-end">
            <label className="grid gap-1.5 text-[13px] font-medium" htmlFor="pathway-intervention">
              Gap to test
              <Select id="pathway-intervention" value={chosen} options={choices} onChange={(value) => setIntervention(value as GapType | typeof MENTION)} />
            </label>
            <p className="text-sm">{chosen === MENTION ? MENTION_TEST : GAP_TEST[chosen]}.</p>
          </div>
          {mention && mentionPage ? (
            <label className="grid gap-1.5 text-[13px] font-medium" htmlFor="pathway-mention-page">
              Page to get the mention on
              <Select
                id="pathway-mention-page" block value={mentionPage.url} onChange={setMentionUrl}
                options={others.map((page) => ({ value: page.url, label: `${page.host}: ${page.title || page.url}`, group: reachText(page.reach) }))}
              />
            </label>
          ) : null}
          <div>
            <Tooltip content="No model call. Nothing runs until you start the experiment.">
              <Button
                type="button" variant="default" disabled={!data.active || open.isPending || (mention && !mentionPage)}
                onClick={() => open.mutate(mention ? mentionPage?.url ?? null : null)}
              >
                <FlaskConical aria-hidden />Open in Simulate
              </Button>
            </Tooltip>
          </div>
          {pageUrl && opened.length ? (
            <div className="grid gap-2 border-t border-[var(--line)] pt-3" role="group" aria-label="Draft a rewrite">
              <h3 className="flex items-center gap-1.5 text-sm font-medium">
                Draft a rewrite of your page
                <InfoTip label="About drafting a rewrite">
                  <p>The rewrite is added to the change only if it keeps every number and link on the page and adds no number, link or name.</p>
                  <p>Read it before you rely on it: the check cannot tell whether a sentence says something your page does not.</p>
                </InfoTip>
              </h3>
              <p className="muted text-sm">
                Rewrites <span className="break-all">{pageUrl}</span> to answer the question{detail.questions.length === 1 ? "" : "s"} directly.
              </p>
              <div className="flex flex-wrap items-end gap-3">
                <label className="grid gap-1.5 text-[13px] font-medium" htmlFor="rewrite-world">
                  Change to add it to
                  <Select id="rewrite-world" value={world} options={opened.map((w) => ({ value: w.id, label: w.name }))} onChange={setRewriteWorld} />
                </label>
                <Tooltip content={`One model call on ${data.rewrite_model}.`}>
                  <Button type="button" variant="outline" disabled={!world || drafting || draft.isPending || !data.model_configured} onClick={() => draft.mutate(world)}><PenLine aria-hidden />
                    Draft a rewrite
                  </Button>
                </Tooltip>
                <span className="muted self-center text-sm">1 model call</span>
              </div>
              {!data.model_configured ? <p className="notice text-sm">Add a model API key on the server to draft a rewrite.</p> : null}
              {data.rewrites.length ? (
                <p className="text-sm" role="status">
                  {rewriteText(data.rewrites[0])}{" "}
                  {data.rewrites[0].result?.kept && data.rewrites[0].world_id ? (
                    <Link className="link" to={`/projects/${projectId}/changes/${data.rewrites[0].world_id}`}>Read it in the change</Link>
                  ) : null}
                </p>
              ) : null}
            </div>
          ) : null}
          {data.experiment_list.length ? (
            <div>
              <h3 className="text-sm font-medium">Experiments on this pathway</h3>
              <ul className="mt-1 grid gap-1 text-sm">
                {data.experiment_list.map((experiment) => (
                  <li key={experiment.id}>
                    <Link className="link" to={`/projects/${projectId}/experiments/${experiment.id}`}>{experiment.name}</Link>{" "}
                    <span className="muted">
                      {STATUS_WORD[experiment.status as Experiment["status"]] ?? experiment.status}
                      {experiment.verdict ? `, ${verdictLabel(experiment.verdict as Verdict).toLowerCase()}` : ""}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </section>
        <AnswerPanel
          projectId={projectId}
          answers={answers.flatMap((group) =>
            group.answers.map((answer) => ({ id: answer.conversation_id, label: `${engineName(group.target)}: answer ${answer.number}` })),
          )}
        />
      </div>
    </div>
  );
}

const OTHERS_SHOWN = 6;

/** The third-party pages the engines cited where they did not cite the project, with whether a mention could be had there. */
function OtherSites({ pages, total, sites, projectId, questions }: { pages: OtherPage[]; total: number; sites: number; projectId: string; questions: number }) {
  const [all, setAll] = useState(false);
  const shown = all ? pages : pages.slice(0, OTHERS_SHOWN);
  const unsorted = pages.filter((page) => !page.reach).length;
  return (
    <section className="panel grid gap-3 p-5" aria-label="Other sites the engines cited">
      <div>
        <h2 className="flex items-center gap-1.5 text-base font-medium">
          Other sites the engines cited
          <InfoTip label="About other sites">
            <p>Pages of other sites that the engines cited for {questions === 1 ? "this question" : "these questions"} when they did not cite you.</p>
            <p>A mention of you on one of them is another way into the same answers.</p>
            <p><strong className="font-medium">{REACH_LABEL.ask}:</strong> {REACH_HINT.ask}</p>
            <p><strong className="font-medium">{REACH_LABEL.post}:</strong> {REACH_HINT.post}</p>
          </InfoTip>
        </h2>
        <p className="muted text-sm">
          {sites
            ? `A mention could be asked for or posted on ${sites} site${sites === 1 ? "" : "s"}.`
            : "None of these sites is known to take a mention yet."}
          {unsorted ? <> {unsorted} page{unsorted === 1 ? " is" : "s are"} on sites not sorted yet. <Link className="link" to={`/projects/${projectId}/sources`}>Sort them on Sources</Link></> : null}
        </p>
      </div>
      <ul className="grid gap-2">
        {shown.map((page) => (
          <li key={page.url} className="flex min-w-0 flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 text-sm">
            <span className="min-w-0 flex-1 basis-64">
              <a className="link break-words" href={page.url} target="_blank" rel="noreferrer">{page.title || page.url}</a>
              <span className="muted block text-xs">
                {page.host} · cited in {page.runs} answer{page.runs === 1 ? "" : "s"}
                {questions > 1 ? `, for ${page.question_ids.length} of ${questions} questions` : ""}
              </span>
            </span>
            <span className={`reach reach-${page.reach ?? "none"}`}>{reachText(page.reach)}</span>
          </li>
        ))}
      </ul>
      {total > OTHERS_SHOWN ? (
        <p className="text-[13px]">
          {pages.length > OTHERS_SHOWN ? (
            <button type="button" className="link" aria-expanded={all} onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show ${pages.length}`}</button>
          ) : null}
          {all && total > pages.length ? <span className="muted"> · The first {pages.length} of {total} pages.</span> : null}
        </p>
      ) : null}
    </section>
  );
}

/** One engine's answers to one question: how often it cited the project, what it searched and what it cited instead. */
function Engine({ engine, edges, answers, questionPage }: { engine: EngineEvidence; edges: PathwayEdge[]; answers?: EngineAnswers; questionPage: string }) {
  const cited = edges.filter((edge) => edge.kind === "answer_source");
  const more = answers ? answers.total - answers.answers.length : 0;
  return (
    <div className="grid gap-1.5 rounded-lg border border-[var(--line)] p-3 text-[13px]">
      <p>
        <strong className="font-medium">{uncitedText(engine)}.</strong>{" "}
        <Tooltip content={GAP_HINT[engine.gap]}><span className={`class-pill gap-${engine.gap}`}>{GAP_LABEL[engine.gap]}</span></Tooltip>
        {engine.competitor_runs ? <span className="muted"> A competitor appeared in {engine.competitor_runs}.</span> : null}
      </p>
      {answers?.answers.length ? (
        <p>
          <span className="muted">Answers: </span>
          {answers.answers.map((answer, index) => (
            <span key={answer.conversation_id}>
              {index ? " · " : ""}
              <AnswerLink id={answer.conversation_id} className="link whitespace-nowrap">Answer {answer.number}</AnswerLink>
              {answer.mentioned ? <span className="muted"> ({answer.not_found ? "could not find you" : "named you"})</span> : null}
            </span>
          ))}
          {more > 0 ? <> · <Link className="link whitespace-nowrap" to={questionPage}>and {more} more</Link></> : null}
        </p>
      ) : null}
      {engine.page_url ? (
        <p>
          Your page: <a className="link break-all" href={engine.page_url} target="_blank" rel="noreferrer">{engine.page_url}</a>{" "}
          <span className="muted">{engine.page_from ? PAGE_FROM[engine.page_from] : ""}</span>
        </p>
      ) : (
        <p className="muted">No page of yours is known for this question.</p>
      )}
      {engine.queries.length ? (
        <p>
          <span className="muted">{engineName(engine.target)} searched for: </span>
          {engine.queries.map((query, index) => <span key={query}>{index ? "; " : ""}“{query}”</span>)}
        </p>
      ) : (
        <p className="muted">{engineName(engine.target)} did not search.</p>
      )}
      {cited.length ? (
        <details>
          <summary className="cursor-pointer">It cited {cited.length} other source{cited.length === 1 ? "" : "s"}</summary>
          <ul className="mt-1.5 grid gap-1">
            {cited.map((edge) => (
              <li key={edge.to} className="min-w-0">
                <a className="link break-all" href={edge.to} target="_blank" rel="noreferrer">{edge.title || edge.to}</a>{" "}
                <span className="muted">
                  {whoseText(edge.owner ?? "third_party", edge.reach)}, in {edge.runs} answer{edge.runs === 1 ? "" : "s"}
                </span>
              </li>
            ))}
          </ul>
        </details>
      ) : (
        <p className="muted">It cited no source.</p>
      )}
    </div>
  );
}
