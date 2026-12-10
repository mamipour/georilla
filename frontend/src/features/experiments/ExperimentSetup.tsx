import { Check, Copy } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { api, ApiError } from "@/api/client";
import { Select } from "@/components/Select";
import { GAP_LABEL, ruleText, type FromPathway } from "@/features/bridge/types";
import type { Experiment, Question, World } from "@/features/experiments/types";
import { WorldDiff } from "@/features/experiments/WorldDiff";
import { Button, buttonVariants } from "@/components/Button";
import { InfoTip, Tooltip } from "@/components/Tooltip";

type Capabilities = { openai_configured: boolean; models: string[]; efforts: string[] };
type Estimate = { runs_sampled: number; prompt_tokens: number | null; completion_tokens: number | null; cost_per_run: number | null };

const INPUT = "mt-1.5 h-10 w-full rounded-lg border bg-[var(--surface)] px-3 text-sm";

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
  // Opened from a Pathway: the treatment world and its drafted rule already exist.
  const arrived = useLocation().state as FromPathway | null;
  const from = arrived?.pathway ? arrived : null;
  const [name, setName] = useState(from?.pathway.name ?? "");
  const [hypothesis, setHypothesis] = useState(
    from ? `Testing "${GAP_LABEL[from.pathway.gap_type].toLowerCase()}" for the need "${from.need}": with the drafted rule, answers cite us more often.` : "",
  );
  const [baseline, setBaseline] = useState(from?.pathway.baseline_world_id ?? "");
  const [treatment, setTreatment] = useState(from?.pathway.world_id ?? "");
  const [chosen, setChosen] = useState<Set<string>>(new Set(from?.pathway.question_ids ?? []));
  const [n, setN] = useState(5);
  const [model, setModel] = useState("");
  const [effort, setEffort] = useState("default");
  const [targetPages, setTargetPages] = useState("");
  const [error, setError] = useState("");

  const capabilities = useQuery({
    queryKey: ["capabilities"],
    queryFn: () => api<Capabilities>("/api/v1/capabilities"),
  });
  const worlds = useQuery({
    queryKey: ["worlds", projectId],
    queryFn: () => api<{ worlds: World[] }>(`/api/v1/projects/${projectId}/worlds`),
  });
  const questions = useQuery({
    queryKey: ["questions", projectId],
    queryFn: () => api<{ questions: Question[] }>(`/api/v1/projects/${projectId}/questions`),
  });

  const estimate = useQuery({
    queryKey: ["run-estimate", projectId, model],
    enabled: Boolean(model),
    queryFn: () => api<Estimate>(`/api/v1/projects/${projectId}/run-estimate?model=${encodeURIComponent(model)}`),
  });

  const worldList = useMemo(() => worlds.data?.worlds ?? [], [worlds.data]);
  const questionList = useMemo(() => questions.data?.questions ?? [], [questions.data]);
  const models = useMemo(() => capabilities.data?.models ?? [], [capabilities.data]);

  useEffect(() => {
    if (!model && models.length) setModel(models[0]);
  }, [model, models]);
  useEffect(() => {
    if (!baseline && worldList.length) setBaseline((worldList.find((w) => w.is_default) ?? worldList[0]).id);
  }, [baseline, worldList]);
  useEffect(() => {
    // Every question is selected until the user changes the selection.
    setChosen((current) => (current.size ? current : new Set(questionList.map((q) => q.id))));
  }, [questionList]);

  const copyBaseline = useMutation({
    mutationFn: () =>
      api<World>(`/api/v1/worlds/${baseline}/copy`, { method: "POST", body: JSON.stringify({ name: "" }) }),
    onSuccess: (world) => {
      setError("");
      setTreatment(world.id);
      void queryClient.invalidateQueries({ queryKey: ["worlds", projectId] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not copy the world"),
  });

  const create = useMutation({
    mutationFn: () =>
      api<Experiment>(`/api/v1/projects/${projectId}/experiments`, {
        method: "POST",
        body: JSON.stringify({
          name,
          hypothesis,
          baseline_world_id: baseline,
          treatment_world_id: treatment,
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

  const runs = chosen.size * 2 * n;
  const ready = name.trim() && baseline && treatment && chosen.size > 0 && model;
  const worldOptions = worldList.map((w) => ({ value: w.id, label: w.is_default ? `${w.name} (default)` : w.name }));

  return (
    <div className="page">
      <form className="page-narrow" onSubmit={onSubmit} aria-label="New experiment">
        <h1 className="page-title">New experiment</h1>
        {from ? (
          <section className="panel grid gap-2 p-5" aria-label="From a pathway">
            <h2 className="text-sm font-medium">From the pathway “{from.need}”</h2>
            <p className="muted text-sm">
              A new world, {from.pathway.world_name}, was made from your default world with {from.pathway.rules.length === 1 ? "this rule" : "these rules"} drafted.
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

        <section className="panel grid gap-4 p-5" aria-label="Worlds">
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="grid gap-1.5 text-[13px] font-medium" htmlFor="baseline-world">
              Baseline world
              <Select id="baseline-world" block value={baseline} options={worldOptions} onChange={setBaseline} placeholder="Choose a world" />
            </label>
            <label className="grid gap-1.5 text-[13px] font-medium" htmlFor="treatment-world">
              Treatment world
              <Select id="treatment-world" block value={treatment} options={worldOptions} onChange={setTreatment} placeholder="Choose a world" />
            </label>
          </div>
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <Button type="button" variant="outline" disabled={!baseline || copyBaseline.isPending} onClick={() => copyBaseline.mutate()}><Copy aria-hidden />
              Copy the baseline as a new treatment world
            </Button>
            {treatment ? (
              <Link className="link" to={`/projects/${projectId}/worlds/${treatment}`} target="_blank">
                Edit the treatment world's rules
              </Link>
            ) : null}
            <InfoTip label="About the treatment world">
              <p>The treatment world should be the baseline plus the one change you are testing.</p>
              <p>Its rules are recorded when the experiment starts; later edits do not affect it.</p>
            </InfoTip>
          </div>
          <WorldDiff baselineId={baseline} treatmentId={treatment} />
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
              Runs per question, per world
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
            {chosen.size === 1 ? "" : "s"} × 2 worlds × {n}. Each run calls the model and may search the web.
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
