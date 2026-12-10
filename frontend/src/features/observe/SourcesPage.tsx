import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { api } from "@/api/client";
import { CountBar, ShareBar } from "@/components/widgets";
import { CLASS_LABEL, type ProjectSources, type QuestionRef, type SourceDomain, type SourcePage } from "@/features/observe/types";
import { useSort } from "@/lib/useSort";
import { PageHeading } from "@/components/sections";
import { Tooltip } from "@/components/Tooltip";
import { Badge } from "@/components/Badge";

type SourceRow = SourceDomain | SourcePage;

const RANGES: { label: string; days: number | null }[] = [
  { label: "7 days", days: 7 },
  { label: "30 days", days: 30 },
  { label: "90 days", days: 90 },
  { label: "All time", days: null },
];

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
                      <th scope="col">Whose</th>
                      <th scope="col" aria-sort={order.aria("cited")}><button type="button" className="sort-btn" onClick={() => order.by("cited")}>Cited in</button></th>
                      <th scope="col" aria-sort={order.aria("retrieved")}><button type="button" className="sort-btn" onClick={() => order.by("retrieved")}>Retrieved in</button></th>
                      {view === "domains" ? <th scope="col" aria-sort={order.aria("pages")}><button type="button" className="sort-btn" onClick={() => order.by("pages")}>Pages</button></th> : null}
                      <th scope="col">Questions it was cited for</th>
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
                          <td>
                            <span className={`class-pill class-pill-${row.domain_class ?? "third_party"}`}>
                              {CLASS_LABEL[row.domain_class ?? "third_party"]}
                            </span>
                          </td>
                          <td><CountBar count={row.cited_runs} total={data.runs} unit="runs" /></td>
                          <td><CountBar count={row.retrieved_runs} total={data.runs} unit="runs" /></td>
                          {"pages" in row ? <td>{row.pages}</td> : null}
                          <td className="max-w-[320px]"><QuestionLinks projectId={projectId} questions={row.questions} count={row.question_count} /></td>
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
