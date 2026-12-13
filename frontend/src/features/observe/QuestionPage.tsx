import { Radar } from "lucide-react";
import { dayText } from "@/lib/dates";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { api, ApiError } from "@/api/client";
import { RateChart } from "@/components/charts";
import { Bar, CountBar, Rate } from "@/components/widgets";
import { percent } from "@/features/experiments/types";
import { CLASS_LABEL, rate, type ObservedRun, type QuestionObservations, type TargetObservations } from "@/features/observe/types";
import { Button } from "@/components/Button";
import { InfoTip, Tooltip } from "@/components/Tooltip";
import { AnswerLink, AnswerPanel } from "@/features/conversation/AnswerPanel";
import { Badge } from "@/components/Badge";

export function QuestionPage() {
  const { projectId = "", questionId = "" } = useParams();
  const queryClient = useQueryClient();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const observations = useQuery({
    queryKey: ["observations", questionId],
    queryFn: () => api<QuestionObservations>(`/api/v1/questions/${questionId}/observations`),
    refetchInterval: (query) => ((query.state.data?.targets ?? []).some((t) => t.active > 0) ? 2000 : false),
  });

  const observe = useMutation({
    mutationFn: () =>
      api<{ queued: number; targets: string[]; k: number }>(`/api/v1/questions/${questionId}/observe`, {
        method: "POST",
        body: JSON.stringify({}),
      }),
    onSuccess: (result) => {
      setError("");
      setNotice(`Queued ${result.queued} run${result.queued === 1 ? "" : "s"} on ${result.targets.length} engine${result.targets.length === 1 ? "" : "s"}.`);
      void queryClient.invalidateQueries({ queryKey: ["observations", questionId] });
      void queryClient.invalidateQueries({ queryKey: ["question-stats", projectId] });
    },
    onError: (err) => {
      setNotice("");
      setError(err instanceof ApiError ? err.message : "Could not queue the observation");
    },
  });

  const data = observations.data;
  const targets = data?.targets ?? [];
  const busy = targets.some((target) => target.active > 0);

  return (
    <div className="page">
      <div className="page-wide">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-sm">
              <Link className="link" to={`/projects/${projectId}/questions`}>Questions</Link>
            </p>
            <h1 className="page-title mb-1">{data?.text ?? "Question"}</h1>
            <p className="muted text-sm">
              What real AI engines answer, search for and cite when asked this question.
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <Tooltip content="Answers from real AI engines, not GeoRilla's simulator"><Badge tone="success">Live</Badge></Tooltip>
            <Tooltip content="Asks this question on every engine that has an API key, several times each, because answers vary from run to run. Each run calls a paid API.">
              <Button type="button" variant="default" busy={observe.isPending || busy} onClick={() => observe.mutate()}><Radar aria-hidden />
                {busy ? "Observing…" : "Observe now"}
              </Button>
            </Tooltip>
          </div>
        </div>

        {error ? <p role="alert" className="danger text-sm">{error}</p> : null}
        {notice ? <p role="status" className="muted text-sm">{notice}</p> : null}
        {observations.isPending ? <p className="muted text-sm">Loading…</p> : null}
        {observations.isSuccess && targets.length === 0 ? (
          <p className="panel p-6 text-sm">
            This question has not been observed yet. "Observe now" asks it on every engine that has an API key,
            several times each, because answers vary from run to run. Each run calls a paid API.
          </p>
        ) : null}

        {targets.map((target) => (
          <TargetSection key={target.target} target={target} hasCompetitors={data?.has_competitors ?? false} />
        ))}
        <AnswerPanel
          projectId={projectId}
          answers={targets.flatMap((target) =>
            target.run_list.map((run, index) => ({ id: run.conversation_id, label: `${target.label}: answer ${target.run_list.length - index}` })),
          )}
        />
      </div>
    </div>
  );
}

function TargetSection({ target, hasCompetitors }: { target: TargetObservations; hasCompetitors: boolean }) {
  const runs = target.runs;
  const collecting = target.active > 0;
  return (
    <section className="panel grid grid-cols-1 gap-4 p-5" aria-label={target.label}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex flex-wrap items-center gap-1.5 text-base font-medium">
          {target.label}
          <Tooltip content={searchHint(target)}>
            <span className="class-pill text-xs font-normal">{target.search_forced ? (target.can_force_search === "asked" ? "Search asked for" : "Search required") : "Search left to the engine"}</span>
          </Tooltip>
          {!target.verified_live ? (
            <Tooltip content="This engine's response format was taken from its documentation and has not yet been checked against a live answer.">
              <span className="class-pill text-xs font-normal">Format not checked live</span>
            </Tooltip>
          ) : null}
        </h2>
        <span className="muted text-sm" role="status">
          {collecting ? `${target.active} run${target.active === 1 ? "" : "s"} in progress · ` : ""}
          {runs} completed
          {target.not_completed ? ` · ${target.not_completed} failed` : ""}
        </span>
      </div>
      {target.other_mode_runs ? (
        <p className="muted text-xs">
          {target.other_mode_runs} earlier run{target.other_mode_runs === 1 ? "" : "s"} made with the other search setting {target.other_mode_runs === 1 ? "is" : "are"} kept but not counted here.
        </p>
      ) : null}

      {runs === 0 ? (
        <p className="muted text-sm">
          {collecting ? "First answers usually arrive within a minute." : "No run has completed yet, so there is nothing to report."}
        </p>
      ) : (
        <>
          <dl className="stat-row">
            <div className="stat">
              <dt>Searched the web</dt>
              <dd><Rate value={target.searched_rate} runs={runs} /></dd>
              {target.searched_rate === 0 ? <dd className="stat-note">Answered from memory every time</dd> : null}
            </div>
            <div className="stat">
              <dt>Named you</dt>
              <dd><Rate value={target.mention_rate} runs={runs} /></dd>
              {target.not_found_mentions ? (
                <dd className="stat-note">
                  In {target.not_found_mentions} of them the engine wrote your name only to say it could not find you
                </dd>
              ) : null}
              {target.unconfirmed_mentions ? (
                <dd className="stat-note">
                  In {target.unconfirmed_mentions} run{target.unconfirmed_mentions === 1 ? "" : "s"} a name matched that could be
                  an ordinary word, and no model was available to check it
                </dd>
              ) : null}
            </div>
            <div className="stat">
              <dt>Cited you</dt>
              <dd><Rate value={target.citation_rate} runs={runs} /></dd>
            </div>
            <div className="stat">
              <dt>Your share of cited text</dt>
              <dd>
                <span className="rate">
                  <span className="rate-value">{percent(target.visibility_share, 1)}</span>
                  {target.visibility_share === null ? null : <Bar value={target.visibility_share} />}
                </span>
              </dd>
            </div>
            <div className="stat">
              <dt>
                Open{" "}
                {/* The icon stays with the last word when the label wraps. */}
                <span className="whitespace-nowrap">ground{" "}
                <InfoTip label="About open ground" className="-my-1">
                  <p>{hasCompetitors ? "Runs with no competitor named or cited." : "Add a competitor in Settings to measure this."}</p>
                </InfoTip>
                </span>
              </dt>
              <dd><Rate value={target.openness} runs={runs} /></dd>
            </div>
          </dl>
          {runs < 5 ? <p className="muted text-xs">Fewer than five runs: read these rates as a first look, not a measurement.</p> : null}

          <Answers target={target} hasCompetitors={hasCompetitors} />

          <div>
            <h3 className="mb-2 text-sm font-medium">What the engine searched for</h3>
            {target.queries.length ? (
              <div className="overflow-x-auto" role="region" aria-label="Searches table" tabIndex={0}>
                <table className="result-table" data-num="2">
                  <thead>
                    <tr>
                      <th scope="col">Search</th>
                      <th scope="col">In answers</th>
                    </tr>
                  </thead>
                  <tbody>
                    {target.queries.map((row) => (
                      <tr key={row.query}>
                        <th scope="row" className="font-normal"><span className="inline-block min-w-[12rem] [overflow-wrap:anywhere]">{row.query}</span></th>
                        <td className="whitespace-nowrap">{row.runs} of {runs}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="muted text-sm">
                {target.exposes?.queries ? "It issued no search in these runs." : "This engine does not expose its searches."}
              </p>
            )}
          </div>

          {target.trend.length > 1 ? (
            <div>
              <h3 className="mb-2 text-sm font-medium">By day</h3>
              <RateChart
                label={`${target.label}, rates per day`}
                badge={<Badge tone="success">Live</Badge>}
                series={[
                  { key: "mention_rate", label: "Named you" },
                  { key: "citation_rate", label: "Cited you" },
                  ...(hasCompetitors ? [{ key: "openness", label: "Open ground" }] : []),
                ]}
                days={target.trend.map((day) => ({
                  date: day.date, runs: day.runs,
                  values: { mention_rate: day.mention_rate, citation_rate: day.citation_rate, openness: day.openness },
                }))}
                table={(
                  <div>
                    <table className="result-table" data-num="2 3 4 5 6">
                      <thead>
                        <tr>
                          <th scope="col">Day</th>
                          <th scope="col">Searched</th>
                          <th scope="col">Named you</th>
                          <th scope="col">Cited you</th>
                          <th scope="col">Share of cited text</th>
                          <th scope="col">Open ground</th>
                        </tr>
                      </thead>
                      <tbody>
                        {target.trend.map((day) => (
                          <tr key={day.date}>
                            <th scope="row" className="font-normal">{dayText(day.date)}</th>
                            <td>{rate(day.searched_rate, day.runs)}</td>
                            <td>{rate(day.mention_rate, day.runs)}</td>
                            <td>{rate(day.citation_rate, day.runs)}</td>
                            <td>{percent(day.visibility_share, 1)}</td>
                            <td>{rate(day.openness, day.runs)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              />
            </div>
          ) : null}

          <div>
            <h3 className="mb-2 text-sm font-medium">Sources</h3>
            {target.sources.length ? (
              <div className="overflow-x-auto" role="region" aria-label="Sources table" tabIndex={0}>
                <table className="result-table" data-num="3 4">
                  <thead>
                    <tr>
                      <th scope="col">Page</th>
                      <th scope="col">Whose</th>
                      <th scope="col">Cited in</th>
                      <th scope="col">Retrieved in</th>
                    </tr>
                  </thead>
                  <tbody>
                    {target.sources.slice(0, 15).map((source) => (
                      <tr key={source.url}>
                        <th scope="row" className="max-w-[44ch] font-normal">
                          <a className="link inline-block min-w-[9rem] [overflow-wrap:anywhere]" href={source.url} target="_blank" rel="noopener noreferrer">{source.title || source.url}</a>
                        </th>
                        <td>
                          <span className={`class-pill class-pill-${source.domain_class ?? "third_party"}`}>
                            {CLASS_LABEL[source.domain_class ?? "third_party"]}
                          </span>
                        </td>
                        <td><CountBar count={source.cited_runs} total={runs} /></td>
                        <td><CountBar count={source.retrieved_runs} total={runs} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {target.sources.length > 15 ? <p className="muted mt-2 text-xs">Showing the 15 most cited of {target.sources.length} pages.</p> : null}
              </div>
            ) : (
              <p className="muted text-sm">No source was retrieved or cited in these runs.</p>
            )}
          </div>
        </>
      )}
    </section>
  );
}

const SHOWN_ANSWERS = 10;

/** What one answer did about the project, or why there is no answer. */
function aboutYou(run: ObservedRun): string {
  if (run.status !== "completed") return `${run.status}${run.error_category ? ` (${run.error_category})` : ""}`;
  if (run.cited) return run.mentioned ? "Named and cited you" : "Cited you";
  if (run.mentioned) return run.not_found ? "Could not find you" : "Named you";
  return "Not named";
}

/** One row per answer, so that answers to the same question can be told apart before opening them. */
function Answers({ target, hasCompetitors }: { target: TargetObservations; hasCompetitors: boolean }) {
  const [all, setAll] = useState(false);
  const total = target.run_list.length;
  const rows = all ? target.run_list : target.run_list.slice(0, SHOWN_ANSWERS);
  const searches = Boolean(target.exposes?.queries);
  const first = hasCompetitors ? 4 : 3;          // the first column that holds a number
  return (
    <div>
      <h3 className="mb-2 text-sm font-medium">Answers</h3>
      <div className="overflow-x-auto" role="region" aria-label="Answers table" tabIndex={0}>
        <table className="result-table" data-num={searches ? `${first} ${first + 1}` : `${first}`}>
          <thead>
            <tr>
              <th scope="col">Answer</th>
              <th scope="col">You</th>
              {hasCompetitors ? <th scope="col">Competitors named</th> : null}
              <th scope="col">Sites cited</th>
              {searches ? <th scope="col">Searches</th> : null}
            </tr>
          </thead>
          <tbody>
            {rows.map((run, index) => (
              <tr key={run.id}>
                <th scope="row" className="whitespace-nowrap font-normal">
                  <AnswerLink id={run.conversation_id} className="link">Answer {total - index}</AnswerLink>
                </th>
                {run.status !== "completed" ? (
                  <td className="muted" colSpan={(hasCompetitors ? 3 : 2) + (searches ? 1 : 0)}>{aboutYou(run)}</td>
                ) : (
                  <>
                    <td>{aboutYou(run)}</td>
                    {hasCompetitors ? <td>{run.competitors?.join(", ") || "None"}</td> : null}
                    <td>{run.cited_sites}</td>
                    {searches ? <td>{run.searches}</td> : null}
                  </>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {total > SHOWN_ANSWERS ? (
        <Button type="button" variant="ghost" size="sm" className="mt-2" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? `Show the latest ${SHOWN_ANSWERS}` : `Show all ${total} answers`}
        </Button>
      ) : null}
    </div>
  );
}

/** What the search setting of these runs means for the figures. */
function searchHint(target: TargetObservations): string {
  if (!target.search_forced) return "Search: left to the engine, as when a person asks.";
  return target.can_force_search === "asked"
    ? "Search: asked for in every run (the engine can still decline). These figures show what it finds, not whether it would search unprompted."
    : "Search: required in every run. These figures show what it finds, not whether it would search unprompted.";
}
