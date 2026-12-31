import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FlaskConical, ListFilter, Loader2, RefreshCw, UserPlus } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router";
import { api, ApiError } from "@/api/client";
import { CountBar, ShareBar } from "@/components/widgets";
import { NOT_SORTED, REACH_HINT, REACH_LABEL, type Reach } from "@/features/changes/goals";
import type { FromSource } from "@/features/experiments/ExperimentSetup";
import { CLASS_LABEL, type ProjectSources, type QuestionRef, type SitesStatus, type SourceDomain, type SourcePage } from "@/features/observe/types";
import { useSort } from "@/lib/useSort";
import { PageHeading } from "@/components/sections";
import { InfoTip, Tooltip } from "@/components/Tooltip";
import { Badge } from "@/components/Badge";
import { Button, buttonVariants } from "@/components/Button";
import { Select } from "@/components/Select";

type SourceRow = SourceDomain | SourcePage;

const RANGES: { label: string; days: number | null }[] = [
  { label: "7 days", days: 7 },
  { label: "30 days", days: 30 },
  { label: "90 days", days: 90 },
  { label: "All time", days: null },
];

const REACHES: Reach[] = ["ask", "post", "no", "rival"];
const AUTOMATIC = "automatic";
const SORT_FAILURE: Record<string, string> = {
  model_not_configured: "no model API key is set on the server",
  provider_auth: "the model provider rejected the API key",
  provider_rate_limit: "the model provider's rate limit was reached",
  provider_timeout: "the model took too long",
  provider_unreachable: "the model provider could not be reached",
  interrupted: "the worker stopped before it finished",
};

/** Everything that shows who a site belongs to, or a label, reads again. */
function useRefreshLabels(projectId: string) {
  const queryClient = useQueryClient();
  return (everything = false) => {
    // A new competitor changes what every stored answer counts as, so nothing on screen is kept.
    if (everything) return void queryClient.invalidateQueries();
    for (const key of ["sources", "sites", "change-suggestions", "pathways"]) void queryClient.invalidateQueries({ queryKey: [key, projectId] });
    void queryClient.invalidateQueries({ queryKey: ["pathway"] });
  };
}

/** Make sites a competitor's own. The person's click; no engine or model is called. */
function useAddToCompetitors(projectId: string) {
  const refresh = useRefreshLabels(projectId);
  return useMutation({
    mutationFn: (hosts: string[]) =>
      api<SitesStatus>(`/api/v1/projects/${projectId}/sites/competitors`, { method: "POST", body: JSON.stringify({ hosts }) }),
    onSuccess: () => refresh(true),
  });
}

/** Third-party sites to sort, and the buttons that do it. The cost is on show before the click:
 *  how many sites, in how many model calls. */
function SortSites({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const refresh = useRefreshLabels(projectId);
  const [error, setError] = useState("");
  // The whole list of sites to add is on show before the click, when asked for.
  const [showAll, setShowAll] = useState(false);
  // How many sites the sort started with, when it was started from this page: the count of those done needs it.
  const [started, setStarted] = useState<number | null>(null);
  const status = useQuery({
    queryKey: ["sites", projectId],
    queryFn: () => api<SitesStatus>(`/api/v1/projects/${projectId}/sites`),
    // While a sort is under way, look again every two seconds.
    refetchInterval: (query) => (["queued", "running"].includes(query.state.data?.job?.status ?? "") ? 2000 : false),
  });
  const data = status.data;
  const job = data?.job ?? null;
  const working = job?.status === "queued" || job?.status === "running";
  // When a sort that was under way ends, everything that shows a label reads it again.
  const was = useRef(false);
  useEffect(() => {
    if (was.current && !working) refresh();
    was.current = working;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [working]);
  const sort = useMutation({
    mutationFn: (recheck: boolean) =>
      api<SitesStatus>(`/api/v1/projects/${projectId}/sites/sort`, { method: "POST", body: JSON.stringify({ recheck }) }),
    onSuccess: (next, recheck) => {
      setError("");
      setStarted(recheck ? next.recheck : next.unsorted);
      queryClient.setQueryData(["sites", projectId], next);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not start sorting"),
  });
  const adopt = useAddToCompetitors(projectId);

  if (!data) return null;
  const theirs = data.competitor_sites;
  if (!data.unsorted && !data.recheck && !theirs.length && !working && job?.status !== "failed") return null;
  const left = job?.recheck ? data.recheck : data.unsorted;
  const count = (n: number) => `${n} site${n === 1 ? "" : "s"}`;
  const calls = (n: number) => `${n} model call${n === 1 ? "" : "s"} on ${data.model}`;
  return (
    <section className="panel grid gap-3 p-5" aria-label="Sort other sites">
      <h2 className="flex items-center gap-1.5 text-sm font-medium">
        Where could you get a mention?
        <InfoTip label="About sorting sites">
          <p>Sorting labels each third-party site: {REACHES.map((reach) => REACH_LABEL[reach].toLowerCase()).join(", ")}.</p>
          <p>
            For each site the model is given the home page's title and opening lines, the titles of up to three of its cited pages,
            and how many stored answers name the site as a product. Each home page is fetched once; no engine is asked anything.
          </p>
          <p>A label you set yourself is never replaced.</p>
        </InfoTip>
      </h2>
      {working ? (
        <p className="flex items-center gap-2 text-sm" role="status">
          <Loader2 aria-hidden size={16} className="shrink-0 animate-spin text-[var(--primary)]" />
          <span>
            {job?.recheck ? "Reading home pages and sorting again…" : "Reading home pages and sorting the sites…"}{" "}
            {started && started >= left ? `${started - left} of ${started} done.` : left ? `${left} left.` : ""}{" "}
            <span className="muted">You can leave this page.</span>
          </span>
        </p>
      ) : (
        <>
          {data.unsorted ? (
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              <p className="min-w-0 flex-1 basis-72 text-sm">
                {data.unsorted} cited site{data.unsorted === 1 ? " is" : "s are"} not sorted yet. The rest were sorted by name: forums and social
                networks, government and the largest publishers.
              </p>
              <span className="muted text-sm">{calls(data.model_calls)}</span>
              <Button type="button" variant="outline" disabled={!data.model_configured || sort.isPending} onClick={() => sort.mutate(false)}>
                <ListFilter aria-hidden />Sort {count(data.unsorted)}
              </Button>
            </div>
          ) : null}
          {data.recheck ? (
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              <p className="min-w-0 flex-1 basis-72 text-sm">
                {count(data.recheck)} {data.recheck === 1 ? "was" : "were"} sorted from the name and page titles alone. Checking again reads
                each site's home page first, which tells a reviewer from a maker that reviews its rivals.
              </p>
              <span className="muted text-sm">{calls(data.recheck_model_calls)}</span>
              <Button type="button" variant="outline" disabled={!data.model_configured || sort.isPending} onClick={() => sort.mutate(true)}>
                <RefreshCw aria-hidden />Check {count(data.recheck)} again
              </Button>
            </div>
          ) : null}
        </>
      )}
      {theirs.length ? (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <p className="min-w-0 flex-1 basis-72 text-sm">
            <span className="inline-flex items-center gap-1">
              {count(theirs.length)} {theirs.length === 1 ? "sells" : "sell"} a rival product and {theirs.length === 1 ? "is" : "are"} not
              among your competitors
              <InfoTip label="About adding competitors">
                <p>They count as third-party sites until they are added.</p>
                <p>
                  A site that carries a competitor's name joins that competitor. Any other becomes a new competitor named after the
                  site, shown here as new.
                </p>
                <p>The stored answers are then counted again; no engine or model is called.</p>
                <p>You can rename or remove a competitor under Settings, Competitors.</p>
              </InfoTip>
            </span>
            <span className="muted block [overflow-wrap:anywhere]">
              {(showAll ? theirs : theirs.slice(0, 12)).map((site) => `${site.host} (${site.new ? "new: " : ""}${site.competitor_name})`).join(", ")}
              {theirs.length > 12 && !showAll ? ` and ${theirs.length - 12} more` : ""}
            </span>
            {theirs.length > 12 ? (
              <Button type="button" variant="link" size="sm" aria-expanded={showAll} onClick={() => setShowAll(!showAll)}>
                {showAll ? "Show fewer" : `Show all ${theirs.length}`}
              </Button>
            ) : null}
          </p>
          <Button type="button" variant="outline" busy={adopt.isPending} onClick={() => adopt.mutate(theirs.map((site) => site.host))}>
            <UserPlus aria-hidden />{theirs.length === 1 ? "Add it as a competitor" : `Add all ${theirs.length} as competitors`}
          </Button>
        </div>
      ) : null}
      {!data.model_configured && (data.unsorted || data.recheck) ? <p className="notice text-sm">Add a model API key on the server to sort the sites.</p> : null}
      {job?.status === "failed" && !working ? (
        <p className="notice text-sm">The last sort did not finish: {SORT_FAILURE[job.error ?? ""] ?? job.error ?? "something went wrong"}.</p>
      ) : null}
      {error ? <p role="alert" className="danger text-sm">{error}</p> : null}
      {adopt.isError ? (
        <p role="alert" className="danger text-sm">
          The sites could not be added{adopt.error instanceof ApiError && adopt.error.message ? `: ${adopt.error.message}` : "."}
        </p>
      ) : null}
    </section>
  );
}

/** What a site's label rests on, in a sentence. */
function basis(row: SourceRow): string | null {
  const why = row.reach_reason ? ` It said: “${row.reach_reason}”` : "";
  switch (row.reach_source) {
    case "manual": return "You set this label.";
    case "name":
      return row.reach_competitor
        ? `The site's name matches your competitor ${row.reach_competitor.name}, and the site is not among its domains. Add it and the site counts as theirs everywhere.`
        : "Sorted by the site's name alone.";
    case "model_page": return `The model read the site's home page and the titles of its cited pages.${why}`;
    case "model_unread": return `The home page could not be read, so the model went by the site's name and the titles of its cited pages.${why}`;
    case "model": return `The model went by the site's name and the titles of its cited pages alone, without reading the site.${why}`;
    default: return null;
  }
}

/** Whose a source is. For a third party's site it says whether a mention could be had there, and can be corrected. */
function Whose({ row, projectId }: { row: SourceRow; projectId: string }) {
  const refresh = useRefreshLabels(projectId);
  const label = useMutation({
    mutationFn: (reach: Reach | null) =>
      api(`/api/v1/projects/${projectId}/sites/label`, { method: "PUT", body: JSON.stringify({ host: row.domain, reach }) }),
    onSuccess: () => refresh(),
  });
  const adopt = useAddToCompetitors(projectId);
  const owner = row.domain_class ?? "third_party";
  if (owner !== "third_party") return <span className={`class-pill class-pill-${owner}`}>{CLASS_LABEL[owner]}</span>;
  const why = basis(row);
  return (
    <span className="grid justify-items-start gap-1">
      <span className="inline-flex items-center gap-1">
        <Select
          className={`reach-select reach-${row.reach ?? "none"}`}
          label={`Can you get a mention on ${row.domain}?`}
          value={row.reach ?? ""}
          placeholder={NOT_SORTED}
          options={[
            ...REACHES.map((reach) => ({ value: reach, label: REACH_LABEL[reach] })),
            ...(row.reach_source === "manual" ? [{ value: AUTOMATIC, label: "Back to automatic" }] : []),
          ]}
          onChange={(value) => label.mutate(value === AUTOMATIC ? null : (value as Reach))}
        />
        {why ? (
          <InfoTip label={`Why ${row.domain} has this label`}>
            <p>{why}</p>
            {row.reach_source !== "manual" ? <p>Change it if it is wrong. Yours is kept.</p> : null}
            {row.reach === "rival" && !row.reach_competitor ? (
              <p>Add as competitor makes a competitor named after the site. Rename or remove it under Settings, Competitors.</p>
            ) : null}
          </InfoTip>
        ) : null}
      </span>
      {row.reach_source === "manual" ? <span className="muted text-xs">Set by you</span> : null}
      {row.reach === "rival" ? (
        <Button
          type="button" variant="outline" size="sm" busy={adopt.isPending} onClick={() => adopt.mutate([row.domain])}
          aria-label={row.reach_competitor ? `Add ${row.domain} to ${row.reach_competitor.name}` : `Add ${row.domain} as a competitor`}
        >
          <UserPlus aria-hidden />{row.reach_competitor ? `Add to ${row.reach_competitor.name}` : "Add as competitor"}
        </Button>
      ) : null}
      {label.isError ? <span role="alert" className="danger text-xs">Could not save</span> : null}
      {adopt.isError ? <span role="alert" className="danger text-xs">Could not add</span> : null}
    </span>
  );
}

/** Where real AI engines get their answers for this project's questions. */
export function SourcesPage() {
  const { projectId = "" } = useParams();
  const [days, setDays] = useState<number | null>(null);
  const [view, setView] = useState<"domains" | "pages">("domains");

  const sources = useQuery({
    queryKey: ["sources", projectId, days],
    queryFn: () => api<ProjectSources>(`/api/v1/projects/${projectId}/sources${days ? `?days=${days}` : ""}`),
  });
  const data = sources.data;
  // The server sends the most cited first; the table can re-sort what it shows.
  const order = useSort<"cited" | "retrieved" | "pages">({ key: "cited", descending: true });
  const rows = order.apply<SourceRow>(view === "domains" ? data?.domains ?? [] : data?.pages ?? [], (row, key) =>
    key === "cited" ? row.cited_runs : key === "retrieved" ? row.retrieved_runs : "pages" in row ? row.pages : null,
  );
  const total = view === "domains" ? data?.domain_count ?? 0 : data?.page_count ?? 0;
  const cited = data ? data.cited_domains_by_class.own + data.cited_domains_by_class.competitor + data.cited_domains_by_class.third_party : 0;

  return (
    <div className="page">
      <div className="page-wide">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <PageHeading section="sources" className="mb-1">Sources</PageHeading>
            <p className="muted text-sm">
              The domains and pages real AI engines retrieved and cited when asked your questions.
            </p>
          </div>
          <Tooltip content="From real AI engines, not GeoRilla's simulator"><Badge tone="success">Live</Badge></Tooltip>
        </div>

        <div className="flex flex-wrap items-center gap-4">
          <div className="segmented" role="group" aria-label="Date range">
            {RANGES.map((range) => (
              <button key={range.label} type="button" aria-pressed={days === range.days} onClick={() => setDays(range.days)}>
                {range.label}
              </button>
            ))}
          </div>
          <div className="segmented" role="group" aria-label="Group by">
            <button type="button" aria-pressed={view === "domains"} onClick={() => setView("domains")}>Domains</button>
            <button type="button" aria-pressed={view === "pages"} onClick={() => setView("pages")}>Pages</button>
          </div>
        </div>

        {sources.isPending ? <p className="muted text-sm">Loading…</p> : null}
        {sources.isError ? <p role="alert" className="danger text-sm">The sources could not be loaded.</p> : null}

        {data ? (
          <>
            <p className="muted text-sm" role="status">
              From {data.runs} completed run{data.runs === 1 ? "" : "s"}
              {data.search_forced ? " in which a search was required" : ""}.
              {data.other_mode_runs
                ? ` ${data.other_mode_runs} run${data.other_mode_runs === 1 ? "" : "s"} made with the other search setting ${data.other_mode_runs === 1 ? "is" : "are"} not counted.`
                : ""}
            </p>

            {data.runs && rows.length ? (
              <section className="panel grid gap-3 p-5" aria-label="Whose domains were cited">
                <h2 className="text-sm font-medium">Whose domains the engines cited</h2>
                <ShareBar
                  label="Cited domains by owner"
                  unit={`cited domain${cited === 1 ? "" : "s"}`}
                  parts={[
                    { key: "own", label: "yours", count: data.cited_domains_by_class.own },
                    { key: "competitor", label: data.cited_domains_by_class.competitor === 1 ? "competitor's" : "competitors'", count: data.cited_domains_by_class.competitor },
                    { key: "third_party", label: "third party", count: data.cited_domains_by_class.third_party },
                  ]}
                />
              </section>
            ) : null}

            {data.runs && rows.length ? <SortSites projectId={projectId} /> : null}

            {rows.length === 0 ? (
              <p className="panel p-6 text-sm">
                {data.runs === 0
                  ? data.other_mode_runs
                    ? "No runs under the current search setting. Observe again, or switch the setting back in Settings to see the earlier runs."
                    : days
                      ? "No sources in this date range."
                      : "No question has been observed yet. Open Questions and choose Observe all."
                  : "The engines retrieved and cited nothing in these runs: they answered from memory. Settings has an option to make every observation search the web."}
              </p>
            ) : (
              <section className="panel table-sticky p-4 pt-0" aria-label={view === "domains" ? "Domains" : "Pages"} tabIndex={0}>
                <table className="result-table" data-num={view === "domains" ? "3 4 5" : "3 4"}>
                  <thead>
                    <tr>
                      <th scope="col">{view === "domains" ? "Domain" : "Page"}</th>
                      <th scope="col">
                        <span className="inline-flex items-center gap-1">
                          Whose
                          <InfoTip label="About whose a source is">
                            <p>Yours, a competitor's, or someone else's. For someone else's site, whether you could get a mention there:</p>
                            {REACHES.map((reach) => <p key={reach}><strong className="font-medium">{REACH_LABEL[reach]}:</strong> {REACH_HINT[reach]}</p>)}
                            <p>The info icon beside a label says what it rests on. Change a label that is wrong. Yours is kept.</p>
                          </InfoTip>
                        </span>
                      </th>
                      <th scope="col" aria-sort={order.aria("cited")}><button type="button" className="sort-btn" onClick={() => order.by("cited")}>Cited in</button></th>
                      <th scope="col" aria-sort={order.aria("retrieved")}><button type="button" className="sort-btn" onClick={() => order.by("retrieved")}>Retrieved in</button></th>
                      {view === "domains" ? <th scope="col" aria-sort={order.aria("pages")}><button type="button" className="sort-btn" onClick={() => order.by("pages")}>Pages</button></th> : null}
                      <th scope="col">Questions it was cited for</th>
                      {view === "pages" ? <th scope="col"><span className="sr-only">Test</span></th> : null}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((row) => {
                      const key = "url" in row ? row.url : row.domain;
                      return (
                        <tr key={key}>
                          <th scope="row" className="max-w-[340px] font-normal">
                            {"url" in row ? (
                              <>
                                <a className="link break-words" href={row.url} target="_blank" rel="noreferrer">{row.title || row.url}</a>
                                <span className="muted block break-all text-xs">{row.url}</span>
                              </>
                            ) : (
                              <span className="inline-block min-w-[9rem] [overflow-wrap:anywhere]">{row.domain}</span>
                            )}
                          </th>
                          <td><Whose row={row} projectId={projectId} /></td>
                          <td><CountBar count={row.cited_runs} total={data.runs} unit="runs" /></td>
                          <td><CountBar count={row.retrieved_runs} total={data.runs} unit="runs" /></td>
                          {"pages" in row ? <td>{row.pages}</td> : null}
                          <td className="max-w-[320px]"><QuestionLinks projectId={projectId} questions={row.questions} count={row.question_count} /></td>
                          {"url" in row ? (
                            <td>
                              {/* A mention is worth testing on a cited page of a site that is not out of reach, nor a rival's. */}
                              {(row.domain_class ?? "third_party") === "third_party" && row.reach !== "no" && row.reach !== "rival" && row.cited_runs > 0 ? (
                                <Link
                                  className={buttonVariants({ variant: "outline", size: "sm" })}
                                  to={`/projects/${projectId}/experiments/new`}
                                  state={{ mention: { url: row.url, title: row.title, question_ids: row.question_ids } } satisfies FromSource}
                                  aria-label={`Test a mention on ${row.title || row.url}`}
                                >
                                  <FlaskConical aria-hidden />Test a mention
                                </Link>
                              ) : null}
                            </td>
                          ) : null}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                {total > rows.length ? (
                  <p className="muted mt-3 text-xs">Showing the {rows.length} most cited of {total}.</p>
                ) : null}
              </section>
            )}
          </>
        ) : null}
      </div>
    </div>
  );
}

function QuestionLinks({ projectId, questions, count }: { projectId: string; questions: QuestionRef[]; count: number }) {
  if (count === 0) return <span className="muted">Retrieved, never cited</span>;
  return (
    // One bullet per question with a hanging indent, so a question that wraps still reads as one item.
    <ul className="link-list grid gap-1.5">
      {questions.map((question) => (
        <li key={question.id}>
          <Link className="link" to={`/projects/${projectId}/questions/${question.id}`}>{question.text}</Link>
        </li>
      ))}
      {count > questions.length ? <li className="muted list-none">and {count - questions.length} more</li> : null}
    </ul>
  );
}
