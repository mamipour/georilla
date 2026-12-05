import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/api/client";
import { CLASS_LABEL, type RunObservation } from "@/features/observe/types";

const ORDINAL = ["", "first", "second", "third", "fourth", "fifth"];

/** What one live answer holds beyond its text: who it named, what it searched, its sources, the raw response. */
export function ObservationPanel({ observation }: { observation: RunObservation }) {
  const [showRaw, setShowRaw] = useState(false);
  const raw = useQuery({
    queryKey: ["observation-raw", observation.run_id],
    queryFn: () => api<RunObservation>(`/api/v1/runs/${observation.run_id}/observation?raw=1`),
    enabled: showRaw,
  });
  const cited = observation.sources.filter((source) => source.cited);
  const retrieved = observation.sources.filter((source) => !source.cited);
  const unconfirmed = observation.mention_checks.filter((check) => check.confirmed === null);
  const rejected = observation.mention_checks.filter((check) => check.confirmed === false);

  return (
    <section className="panel mx-auto mb-6 grid w-full max-w-[800px] gap-4 p-5 text-sm" aria-label="About this answer">
      <div>
        <h2 className="mb-1 text-sm font-medium">Who it named</h2>
        {observation.mentions.length ? (
          <ul className="flex flex-wrap gap-x-4 gap-y-1">
            {observation.mentions.map((mention) => (
              <li key={`${mention.kind}-${mention.name}`}>
                <mark className={`mention mention-${mention.kind}`}>{mention.name}</mark>{" "}
                <span className="muted">
                  {mention.kind === "brand" ? "you" : "competitor"}, named {ORDINAL[mention.position] ?? `${mention.position}th`}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">Neither you nor a listed competitor.</p>
        )}
        {rejected.length ? (
          <p className="muted mt-1 text-xs">
            Not counted: {rejected.map((check) => `"${check.matched}"`).join(", ")} appeared as an ordinary word, as judged by a model.
          </p>
        ) : null}
        {unconfirmed.length ? (
          <p className="muted mt-1 text-xs">
            Counted without a check: {unconfirmed.map((check) => `"${check.matched}"`).join(", ")} could be an ordinary word and no model was available.
          </p>
        ) : null}
      </div>

      <div>
        <h2 className="mb-1 text-sm font-medium">What it searched for</h2>
        {observation.queries.length ? (
          <ul className="grid gap-0.5">
            {observation.queries.map((query, index) => <li key={`${index}-${query}`} className="break-words">{query}</li>)}
          </ul>
        ) : (
          <p className="muted">Nothing: it answered without searching.</p>
        )}
        <p className="muted mt-1 text-xs">
          {observation.forced_search ? "A search was required for this run." : "The engine was free to search or not."}
        </p>
      </div>

      <div>
        <h2 className="mb-1 text-sm font-medium">Sources</h2>
        {observation.sources.length ? (
          <>
            <SourceList title={`Cited (${cited.length})`} sources={cited} />
            {retrieved.length ? (
              <details className="mt-2">
                <summary className="cursor-pointer">Retrieved but not cited ({retrieved.length})</summary>
                <SourceList sources={retrieved} />
              </details>
            ) : null}
          </>
        ) : (
          <p className="muted">None.</p>
        )}
      </div>

      {observation.has_raw ? (
        <details onToggle={(event) => setShowRaw((event.target as HTMLDetailsElement).open)}>
          <summary className="cursor-pointer font-medium">Raw response from the engine</summary>
          <p className="muted my-1 text-xs">
            Stored exactly as it arrived{observation.received_at ? ` on ${new Date(observation.received_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}` : ""}.
            Everything above is derived from it (parser version {observation.extractor_version ?? "unknown"}).
          </p>
          {raw.isPending && showRaw ? <p className="muted">Loading…</p> : null}
          {raw.isError ? <p role="alert" className="danger">The raw response could not be loaded.</p> : null}
          {raw.data ? (
            <pre className="raw-output" tabIndex={0} aria-label="Raw response">{JSON.stringify(raw.data.raw, null, 2)}</pre>
          ) : null}
        </details>
      ) : null}
    </section>
  );
}

function SourceList({ title, sources }: { title?: string; sources: RunObservation["sources"] }) {
  return (
    <>
      {title ? <p className="muted text-xs">{title}</p> : null}
      <ul className="mt-1 grid gap-1">
        {sources.map((source) => (
          <li key={`${source.number}-${source.url}`} className="flex items-baseline gap-2">
            <span className={`class-pill class-pill-${source.domain_class ?? "third_party"} shrink-0`}>
              {CLASS_LABEL[source.domain_class ?? "third_party"]}
            </span>
            <a className="link min-w-0 break-words" href={source.url} target="_blank" rel="noreferrer">{source.title || source.url}</a>
          </li>
        ))}
      </ul>
    </>
  );
}
