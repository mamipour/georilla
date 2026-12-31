import { Check, Globe } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useLayoutEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import { api, ApiError } from "@/api/client";
import { Select } from "@/components/Select";
import { GAP_LABEL, MENTION, ruleText, type FromPathway } from "@/features/bridge/types";
import { ChangeEditor } from "@/features/changes/ChangeEditor";
import type { Seed } from "@/features/changes/GoalDialog";
import { JUDGED_ON_TEXT, judgedOn, useGoals } from "@/features/changes/goals";
import { AS_IT_IS, changeLabel, createChange, describeCounts, liveChanges, totalRules, useChanges, useDefaultWorld, type Change } from "@/features/changes/changes";
import type { Experiment, Question } from "@/features/experiments/types";
import { Button, buttonVariants } from "@/components/Button";
import { InfoTip, Tooltip } from "@/components/Tooltip";

type Capabilities = { openai_configured: boolean; models: string[]; efforts: string[] };
type Estimate = { runs_sampled: number; prompt_tokens: number | null; completion_tokens: number | null; cost_per_run: number | null };

/** What the form is given when it is opened from Sources, for a page to test a mention on. */
export type FromSource = { mention: { url: string; title: string; question_ids: string[] } };

const INPUT = "mt-1.5 h-10 w-full rounded-lg border bg-[var(--surface)] px-3 text-sm";

const siteOf = (url: string) => {
  try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return url; }
};

/** A rough size for the experiment, from what earlier runs in this project used. */
export function estimateText(estimate: Estimate | undefined, runs: number): string {
  if (!estimate) return "";
  if (!estimate.runs_sampled || estimate.prompt_tokens === null || estimate.completion_tokens === null) {
    return "No earlier runs on this model to estimate tokens or cost from.";
  }
  const tokens = (estimate.prompt_tokens + estimate.completion_tokens) * runs;
  const size = `About ${Math.round(tokens / 1000).toLocaleString()} thousand tokens, going by ${estimate.runs_sampled} earlier run${estimate.runs_sampled === 1 ? "" : "s"}`;
  if (estimate.cost_per_run === null) return `${size}. No price is configured for this model, so there is no cost estimate.`;
  return `${size}: roughly ${(estimate.cost_per_run * runs).toFixed(2)} at the configured price.`;
}

export function ExperimentSetup() {
  const { projectId = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  // Opened from a Pathway: the change and its drafted rule already exist.
  const arrived = useLocation().state as Partial<FromPathway & FromSource> | null;
  const from = arrived?.pathway ? (arrived as FromPathway) : null;
  // Opened for a page to get a mention on, from a Pathway or from Sources: its form opens at once.
  const mention = from?.pathway.goal ?? arrived?.mention ?? null;
  const [openFor, setOpenFor] = useState<Seed | null>(
    mention ? { kind: "other", url: mention.url, title: mention.title, questionIds: mention.question_ids } : null,
  );
  const opened = useCallback(() => setOpenFor(null), []);
  const [name, setName] = useState(from?.pathway.name ?? (mention ? `A mention on ${siteOf(mention.url)}` : ""));
  const [hypothesis, setHypothesis] = useState(
    mention
      ? `${from ? `For the need "${from.need}": if` : "If"} ${siteOf(mention.url)} said what we offer, answers name us more often.`
      : from && from.pathway.gap_type !== MENTION
        ? `Testing "${GAP_LABEL[from.pathway.gap_type].toLowerCase()}" for the need "${from.need}": with the drafted rule, answers cite us more often.`
        : "",
  );
  // The change under test is a world of its own. None exists until something is added to it,
  // unless the page was opened for one: from a pathway, or with ?change= from a draft.
  const [asked] = useSearchParams();
  const [changeId, setChangeId] = useState<string | null>(from?.pathway.world_id ?? asked.get("change"));
  // The change the page was opened for. It is shown only once a fresh list says no experiment tests it.
  const [openedFor] = useState(changeId);
  const [taken, setTaken] = useState<Change | null>(null);
  const [chosen, setChosen] = useState<Set<string>>(new Set(from?.pathway.question_ids ?? arrived?.mention?.question_ids ?? []));
  const [n, setN] = useState(5);
  const [model, setModel] = useState("");
  const [effort, setEffort] = useState("default");
  const [targetPages, setTargetPages] = useState("");
  const [error, setError] = useState("");

  const capabilities = useQuery({
    queryKey: ["capabilities"],
    queryFn: () => api<Capabilities>("/api/v1/capabilities"),
  });
  const defaultWorld = useDefaultWorld(projectId);
  const changes = useChanges(projectId);
  const questions = useQuery({
    queryKey: ["questions", projectId],
    queryFn: () => api<{ questions: Question[] }>(`/api/v1/projects/${projectId}/questions`),
  });

  const estimate = useQuery({
    queryKey: ["run-estimate", projectId, model],
    enabled: Boolean(model),
    queryFn: () => api<Estimate>(`/api/v1/projects/${projectId}/run-estimate?model=${encodeURIComponent(model)}`),
  });

  // Every experiment compares with the web as it is: the project's default world.
  const baseline = from?.pathway.baseline_world_id ?? defaultWorld.data?.id ?? "";
  const change = changes.data?.find((row) => row.id === changeId);
  const others = liveChanges(changes.data).filter((row) => row.id !== changeId && totalRules(row.counts) > 0);
  const changed = totalRules(change?.counts) > 0;
  // A list kept from an earlier page may be out of date, so the change waits for a fresh one.
  const settling = changeId !== null && changeId === openedFor && !changes.isFetchedAfterMount;
  const questionList = useMemo(() => questions.data?.questions ?? [], [questions.data]);
  const goals = useGoals(changeId).data;
  // Target pages say which pages count, so they keep the verdict on visibility share.
  const judged = targetPages.trim() ? "visibility_share" : judgedOn(goals);
  const models = useMemo(() => capabilities.data?.models ?? [], [capabilities.data]);

  useEffect(() => {
    if (!model && models.length) setModel(models[0]);
  }, [model, models]);
  useLayoutEffect(() => {
    // A change an experiment already tests is never used as it is: editing it here would alter
    // that experiment. The page drops it before it is shown and offers a copy instead.
    if (!change || change.id !== openedFor || !changes.isFetchedAfterMount || change.experiments.length === 0) return;
    setTaken(change);
    setChangeId(null);
  }, [change, openedFor, changes.isFetchedAfterMount]);
  useEffect(() => {
    // Opened for a draft change that was given a name: start the experiment with that name.
    if (change && !change.experiments.length && change.name !== "Untitled change") setName((current) => current || change.name);
  }, [change]);
  useEffect(() => {
    // Every question is selected until the user changes the selection.
    setChosen((current) => (current.size ? current : new Set(questionList.map((q) => q.id))));
  }, [questionList]);

  function adopted(id: string) {
    setError("");
    setTaken(null);
    setChangeId(id);
    void queryClient.invalidateQueries({ queryKey: ["changes", projectId] });
    void queryClient.invalidateQueries({ queryKey: ["worlds", projectId] });
    return id;
  }

  /** Make the change on the first thing added to it, never on opening the page. */
  async function ensureChange() {
    if (!baseline) throw new Error("The project is still loading");
    return adopted((await createChange(baseline, name.trim() || "Untitled change")).id);
  }

  // An untested change is used as it is. One an experiment already tests is copied, so that
  // editing it here cannot alter the other experiment.
  const reuse = useMutation({
    mutationFn: async (id: string) => {
      const source = others.find((row) => row.id === id);
      if (!source) throw new Error("That change is gone");
      if (source.experiments.length === 0) return source.id;
      return (await api<{ id: string }>(`/api/v1/worlds/${source.id}/copy`, {
        method: "POST",
        body: JSON.stringify({ name: name.trim() || `${changeLabel(source)} (copy)` }),
      })).id;
    },
    onSuccess: adopted,
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not reuse that change"),
  });

  const create = useMutation({
    mutationFn: () =>
      api<Experiment>(`/api/v1/projects/${projectId}/experiments`, {
        method: "POST",
        body: JSON.stringify({
          name,
          hypothesis,
          baseline_world_id: baseline,
          // With nothing changed both sides are the web as it is: a check of run-to-run noise.
          treatment_world_id: changeId ?? baseline,
          question_ids: questionList.filter((q) => chosen.has(q.id)).map((q) => q.id),
          target_pages: targetPages.split("\n").map((line) => line.trim()).filter(Boolean),
          pathway_id: from?.pathway.pathway_id ?? null,
          n,
          model,
          effort,
        }),
      }),
    onSuccess: (experiment) => {
      void queryClient.invalidateQueries({ queryKey: ["experiments", projectId] });
      // The change is tested from now on: a setup page still open for it must learn that.
      void queryClient.invalidateQueries({ queryKey: ["changes", projectId] });
      navigate(`/projects/${projectId}/experiments/${experiment.id}`);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not save the experiment"),
  });

  function toggle(id: string) {
    setChosen((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    create.mutate();
  }

  const chosenIds = useMemo(() => [...chosen], [chosen]);
  const runs = chosen.size * 2 * n;
  const ready = name.trim() && baseline && chosen.size > 0 && model;

  return (
    <div className="page">
      <form className="page-narrow" onSubmit={onSubmit} aria-label="New experiment">
        <h1 className="page-title">New experiment</h1>
        {from && mention ? (
          <section className="panel grid gap-2 p-5" aria-label="From a pathway">
            <h2 className="text-sm font-medium">From the pathway “{from.need}”</h2>
            <p className="muted text-sm">
              Nothing is drafted for a mention: what <span className="break-all">{siteOf(mention.url)}</span> would say about you is yours to write.
              The questions below are this pathway's.
            </p>
          </section>
        ) : from ? (
          <section className="panel grid gap-2 p-5" aria-label="From a pathway">
            <h2 className="text-sm font-medium">From the pathway “{from.need}”</h2>
            <p className="muted text-sm">
              {from.pathway.rules.length === 1 ? "This change was" : "These changes were"} drafted from what the engines did.
              Read {from.pathway.rules.length === 1 ? "it" : "them"} before you start: a draft is a starting point.
            </p>
            <ul className="grid list-disc gap-1 pl-5 text-sm">
              {from.pathway.rules.map((rule) => <li key={rule.id} className="break-words">{ruleText(rule)}</li>)}
            </ul>
          </section>
        ) : null}

        <section className="panel grid gap-4 p-5" aria-label="What you are testing">
          <label className="text-[13px] font-medium" htmlFor="experiment-name">
            Name
            <input id="experiment-name" className={INPUT} value={name} onChange={(e) => setName(e.target.value)} placeholder="Comparison page at /compare" />
          </label>
          <label className="text-[13px] font-medium" htmlFor="experiment-hypothesis">
            Hypothesis
            <textarea
              id="experiment-hypothesis"
              className="mt-1.5 min-h-20 w-full rounded-lg border bg-[var(--surface)] px-3 py-2 text-sm"
              placeholder="Describe the change and the result you expect."
              value={hypothesis}
              onChange={(e) => setHypothesis(e.target.value)}
            />
          </label>
        </section>

        <section className="panel grid gap-3.5 p-5" aria-label="The change">
          <div className="grid gap-1">
            <h2 className="flex items-center gap-1.5 text-base font-semibold">
              What are you changing?
              <InfoTip label="About the change">
                <p>Add the one thing you want to test: a page you could publish, a rewrite, or a place in search results.</p>
                <p>The experiment keeps the changes it starts with; later edits do not affect it.</p>
              </InfoTip>
            </h2>
            <p className="muted text-[13px]">
              Every question is asked on the web as it is today, and again on the same web with this change. Nothing here touches your real site.
            </p>
          </div>
          {settling ? (
            // Until it is known whether an experiment already tests this change, it cannot be edited.
            <p className="muted text-sm" role="status">Loading the change…</p>
          ) : (
            <ChangeEditor
              projectId={projectId}
              worldId={changeId}
              ensure={ensureChange}
              questionIds={chosenIds}
              openFor={openFor}
              onOpened={opened}
              heading={change?.pathway ? <>Drafted from the pathway “{change.pathway.need}”</> : change && changed ? describeCounts(change.counts) : undefined}
            />
          )}
          {taken ? (
            <p className="notice flex flex-wrap items-center justify-between gap-x-4 gap-y-2 text-sm" role="status">
              <span>
                “{changeLabel(taken)}” is already tested by the experiment “{taken.experiments[0].name}”, so it is not used here.
                Nothing is changed until you start from a copy or add a change.
              </span>
              {others.some((row) => row.id === taken.id) ? (
                <Button type="button" variant="outline" size="sm" disabled={reuse.isPending} onClick={() => reuse.mutate(taken.id)}>
                  Start from a copy
                </Button>
              ) : null}
            </p>
          ) : null}
          {!changed && !taken && !settling ? (
            <p className="notice text-sm">
              Nothing is changed yet, so both sides would see the same web and the experiment would only measure run-to-run noise.
            </p>
          ) : null}
          <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t pt-3.5 text-[13px]">
            <span className="inline-flex flex-wrap items-center gap-x-4 gap-y-1">
              <span className="inline-flex items-center gap-1.5">
                <Globe aria-hidden size={14} className="text-[var(--muted)]" />
                <span className="muted">Compared with</span>
                <strong className="font-medium">{AS_IT_IS.toLowerCase()} today</strong>
              </span>
              {changed ? (
                <span className="inline-flex items-center gap-1.5">
                  <span className="muted">Judged on</span>
                  <strong className="font-medium">{JUDGED_ON_TEXT[judged]}</strong>
                  <InfoTip label="About what the result is judged on">
                    <p>A change to a page of yours is judged on visibility share: how much of the answer rests on your pages.</p>
                    <p>A change that touches only other sites' pages cannot make an engine cite yours, so it is judged on mention rate: how often the answer names you.</p>
                  </InfoTip>
                </span>
              ) : null}
            </span>
            <span className="inline-flex flex-wrap items-center gap-x-4 gap-y-2">
              {!changed && others.length ? (
                <label className="inline-flex items-center gap-2" htmlFor="reuse-change">
                  Start from a change you already have
                  <Select
                    id="reuse-change"
                    className="max-w-[260px]"
                    value=""
                    placeholder="Choose one"
                    options={others.map((row) => ({
                      value: row.id,
                      label: changeLabel(row),
                      group: row.experiments.length ? "Tested in an experiment (copied)" : "Not tested yet",
                    }))}
                    onChange={(id) => reuse.mutate(id)}
                  />
                </label>
              ) : null}
              {changeId && changed ? (
                <Link className="link" to={`/projects/${projectId}/explore?change=${changeId}`} target="_blank">Try this change in Explore</Link>
              ) : null}
            </span>
          </div>
        </section>

        <section className="panel grid gap-3 p-5" aria-label="Questions">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-medium">Questions ({chosen.size} of {questionList.length})</h2>
            <Link className="link text-sm" to={`/projects/${projectId}/questions`}>Manage questions</Link>
          </div>
          {questions.isSuccess && questionList.length === 0 ? (
            <p className="notice text-sm">Add questions before setting up an experiment.</p>
          ) : null}
          <ul className="grid gap-1">
            {questionList.map((question) => (
              <li key={question.id}>
                <label className="flex items-start gap-2 rounded-lg px-2 py-1.5 text-sm hover:bg-[var(--hover)]">
                  <input type="checkbox" className="mt-1" checked={chosen.has(question.id)} onChange={() => toggle(question.id)} />
                  <span className="min-w-0">{question.text}</span>
                </label>
              </li>
            ))}
          </ul>
          {chosen.size > 0 && chosen.size < 5 ? (
            <p className="muted text-sm">With fewer than five questions the result shows the difference but gives no verdict.</p>
          ) : null}
        </section>

        <section className="panel grid gap-4 p-5" aria-label="Runs">
          <div className="flex flex-wrap items-end gap-4">
            <label className="text-[13px] font-medium" htmlFor="experiment-n">
              Runs per question, per side
              <input id="experiment-n" type="number" min={1} max={20} className={`${INPUT} w-28`} value={n} onChange={(e) => setN(Number(e.target.value))} />
            </label>
            <label className="grid gap-1.5 text-[13px] font-medium" htmlFor="experiment-model">
              Model
              <Select id="experiment-model" value={model} options={models.map((m) => ({ value: m, label: m }))} onChange={setModel} />
            </label>
            <label className="grid gap-1.5 text-[13px] font-medium" htmlFor="experiment-effort">
              Effort
              <Select id="experiment-effort" value={effort} options={(capabilities.data?.efforts ?? [effort]).map((e) => ({ value: e, label: e }))} onChange={setEffort} />
            </label>
          </div>
          <label className="text-[13px] font-medium" htmlFor="experiment-targets">
            Target pages (optional, one URL per line)
            <textarea
              id="experiment-targets"
              className="mt-1.5 min-h-16 w-full rounded-lg border bg-[var(--surface)] px-3 py-2 text-sm"
              placeholder="Leave empty to count every page on the project's domains."
              value={targetPages}
              onChange={(e) => setTargetPages(e.target.value)}
            />
          </label>
          <p className="text-sm" role="status">
            This experiment will make <strong>{runs}</strong> run{runs === 1 ? "" : "s"}: {chosen.size} question
            {chosen.size === 1 ? "" : "s"} × 2 sides (as it is, with the change) × {n}. Each run calls the model and may search the web.
          </p>
          <p className="muted text-sm">{estimateText(estimate.data, runs)}</p>
        </section>

        {capabilities.data && !capabilities.data.openai_configured ? (
          <p role="alert" className="notice text-sm">Add OPENAI_API_KEY on the server before starting an experiment.</p>
        ) : null}
        {error ? <p role="alert" className="danger text-sm">{error}</p> : null}
        <div className="flex gap-2">
          <Tooltip content="Saving does not start anything. You start the experiment from its page.">
            <Button type="submit" variant="default" disabled={!ready || create.isPending}><Check aria-hidden />Save draft</Button>
          </Tooltip>
          <Link className={buttonVariants({ variant: "secondary" })} to={`/projects/${projectId}/experiments`}>Cancel</Link>
        </div>
      </form>
    </div>
  );
}
