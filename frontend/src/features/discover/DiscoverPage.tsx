import { Check, Pencil, Plus, Sparkles, Trash2, Undo2, X } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { Link, useParams } from "react-router";
import { api, ApiError } from "@/api/client";
import {
  DIRECTNESS_HINT,
  DIRECTNESS_LABEL,
  jobFailure,
  jobSummary,
  ORIGIN_HINT,
  ORIGIN_LABEL,
  type Candidate,
  type DiscoverOverview,
  type JobKind,
  type Offering,
} from "@/features/discover/types";
import type { NeedRow } from "@/features/bridge/types";
import { PageHeading } from "@/components/sections";
import { InfoTip, Tooltip } from "@/components/Tooltip";
import { Button, buttonVariants } from "@/components/Button";
import { Dialog, DialogClose, DialogTitle } from "@/components/Dialog";

const INPUT = "mt-1.5 h-10 w-full rounded-lg border bg-[var(--surface)] px-3 text-sm";
const list = (value: string) => value.split(",").map((part) => part.trim()).filter(Boolean);
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** Discover: say what you sell, generate candidate questions, and decide which ones to track. */
export function DiscoverPage() {
  const { projectId = "" } = useParams();
  const queryClient = useQueryClient();
  const [error, setError] = useState("");
  const fail = (fallback: string) => (err: unknown) => setError(err instanceof ApiError ? err.message : fallback);

  const overview = useQuery({
    queryKey: ["discover", projectId],
    queryFn: () => api<DiscoverOverview>(`/api/v1/projects/${projectId}/discover`),
    refetchInterval: (query) => {
      const status = query.state.data?.job?.status;
      return status === "queued" || status === "running" ? 2000 : false;
    },
  });
  const data = overview.data;
  const job = data?.job ?? null;
  const working = job?.status === "queued" || job?.status === "running";

  // When a job finishes, what it wrote has to appear without a reload.
  const lastStatus = useRef<string | undefined>(undefined);
  useEffect(() => {
    if (lastStatus.current && lastStatus.current !== job?.status && !working) {
      void queryClient.invalidateQueries({ queryKey: ["offerings", projectId] });
      void queryClient.invalidateQueries({ queryKey: ["candidates", projectId] });
      void queryClient.invalidateQueries({ queryKey: ["needs", projectId] });
    }
    lastStatus.current = job?.status;
  }, [job?.status, working, projectId, queryClient]);

  const refresh = () => {
    setError("");
    void queryClient.invalidateQueries({ queryKey: ["discover", projectId] });
    void queryClient.invalidateQueries({ queryKey: ["candidates", projectId] });
    // Reviewing a candidate moves it between a need's two counts; removing an offering unlinks its needs.
    void queryClient.invalidateQueries({ queryKey: ["needs", projectId] });
  };
  const start = useMutation({
    mutationFn: (kind: JobKind) =>
      api(`/api/v1/projects/${projectId}/discover/jobs`, { method: "POST", body: JSON.stringify({ kind }) }),
    onSuccess: refresh,
    onError: fail("Could not start"),
  });

  const calls = (kind: JobKind) => data?.model_calls[kind] ?? 1;
  const blocked = !data?.model_configured
    ? "No model API key is set on the server, so nothing can be generated."
    : !data.has_site_or_description
      ? "The project needs a website or a description to read."
      : "";

  return (
    <div className="page">
      <div className="page-wide">
        <div>
          <PageHeading section="discover" className="mb-1">Discover</PageHeading>
          <p className="muted text-sm">
            Find the questions worth tracking, including ones that never name you or what you sell.
            Nothing here is tracked until you accept it.
          </p>
        </div>
        {error ? <p role="alert" className="danger text-sm">{error}</p> : null}

        <Offerings
          projectId={projectId}
          canSuggest={!blocked && !working}
          suggestHint={blocked || `Reads your home page. ${plural(calls("discover_offerings"), "model call")} on ${data?.model ?? "the model"}.`}
          suggestCost={blocked ? "" : plural(calls("discover_offerings"), "model call")}
          onSuggest={() => start.mutate("discover_offerings")}
          onChanged={refresh}
        />

        <section className="panel grid gap-3 p-5" aria-label="Find questions and needs">
          <h2 className="flex items-center gap-1.5 text-base font-medium">
            Find questions and needs
            <InfoTip label="About finding questions and needs">
              <p>Writes candidate questions from your home page and description, then works out the customer needs behind each offering and writes questions around them.</p>
              <p>A question from your site was not written for a need, so the model also proposes the need it expresses. You accept that with the question.</p>
              <p className="muted">Nothing is tracked until you accept it.</p>
            </InfoTip>
          </h2>
          {data && data.offerings === 0 ? <p className="muted text-sm">Add an offering first to get needs and the questions written around them.</p> : null}
          <div className="flex flex-wrap items-center gap-3">
            <Tooltip content={blocked ? null : `On ${data?.model ?? "the model"}: one call for your site${data?.offerings ? ", one per offering, and one to say which need each of your site's questions expresses" : data?.needs ? ", and one to say which need each of its questions expresses" : ""}.`}>
              <Button
                type="button"
                variant="default"
                disabled={Boolean(blocked)}
                busy={working || start.isPending}
                onClick={() => start.mutate("discover_questions")}
              ><Sparkles aria-hidden />
                Find questions and needs
              </Button>
            </Tooltip>
            <span className="muted text-sm">
              {blocked || plural(calls("discover_questions"), "model call")}
            </span>
          </div>
          {job ? (
            <p className="text-sm" role="status">
              {working
                ? `${job.kind === "discover_offerings" ? "Reading your site" : "Finding questions and needs"}… This usually takes a minute or two, and waits its turn behind runs in progress. You can leave this page.`
                : job.status === "failed"
                  ? <span className="danger">The last run did not finish: {jobFailure(job)}.</span>
                  : `Last run: ${jobSummary(job)}`}
            </p>
          ) : null}
        </section>

        <Needs projectId={projectId} hasOfferings={Boolean(data?.offerings)} />

        <Candidates projectId={projectId} overview={data} onReviewed={refresh} />
      </div>
    </div>
  );
}

const SHOWN_NEEDS = 10;

/** The customer needs worked out from the offerings: what the need-based questions and the pathways are built on. */
function Needs({ projectId, hasOfferings }: { projectId: string; hasOfferings: boolean }) {
  const [all, setAll] = useState(false);
  const needs = useQuery({
    queryKey: ["needs", projectId],
    queryFn: () => api<{ needs: NeedRow[] }>(`/api/v1/projects/${projectId}/needs`),
  });
  const total = needs.data?.needs.length ?? 0;
  const rows = all ? needs.data?.needs ?? [] : (needs.data?.needs ?? []).slice(0, SHOWN_NEEDS);
  return (
    <section className="panel grid gap-3 p-5" aria-label="Customer needs">
      <h2 className="flex items-center gap-1.5 text-base font-medium">
        Customer needs{needs.isSuccess ? ` (${total})` : ""}
        <InfoTip label="About customer needs">
          <p>A need is the problem a customer has before they know your kind of product is the answer.</p>
          <p>“Find questions and needs” works them out from each offering and writes questions around them.</p>
          <p>A need where an AI engine answers without citing you becomes a <Link className="link" to={`/projects/${projectId}/pathways`}>pathway</Link>.</p>
        </InfoTip>
      </h2>
      {needs.isPending ? <p className="muted text-sm">Loading…</p> : null}
      {needs.isError ? <p role="alert" className="danger text-sm">The needs could not be loaded.</p> : null}
      {needs.isSuccess && total === 0 ? (
        <p className="muted text-sm">
          {hasOfferings ? "No needs yet. “Find questions and needs” works them out from your offerings." : "No needs yet. They are worked out from what you sell, so add an offering first."}
        </p>
      ) : null}
      {rows.length ? (
        <div className="overflow-x-auto" role="region" aria-label="Customer needs table" tabIndex={0}>
          <table className="result-table" data-num="3 4">
            <thead>
              <tr>
                <th scope="col">Need</th>
                <th scope="col">Offering</th>
                <th scope="col"><span className="inline-flex items-center gap-1">Accepted<InfoTip label="About accepted"><p>Questions for this need that you accepted.</p></InfoTip></span></th>
                <th scope="col"><span className="inline-flex items-center gap-1">To review<InfoTip label="About to review"><p>Candidates for this need that wait for your review below.</p></InfoTip></span></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id}>
                  <th scope="row" className="min-w-[260px] font-normal">
                    {row.text}
                    {row.origin === "manual" ? <Tooltip content="You added this need on the Pathways page."><span className="class-pill ml-2">Added by you</span></Tooltip> : null}
                  </th>
                  <td>
                    {row.offerings.length
                      ? row.offerings.map((offering) => offering.name).join(", ")
                      : <Tooltip content="The offering this need came from was removed, so it cannot be on a pathway."><span className="muted">Offering removed</span></Tooltip>}
                  </td>
                  <td>{row.questions}</td>
                  <td>{row.candidates}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {total > SHOWN_NEEDS ? (
        <div>
          <Button type="button" variant="ghost" size="sm" aria-expanded={all} onClick={() => setAll(!all)}>
            {all ? `Show the first ${SHOWN_NEEDS}` : `Show all ${total} needs`}
          </Button>
        </div>
      ) : null}
    </section>
  );
}

function Offerings({
  projectId, canSuggest, suggestHint, suggestCost, onSuggest, onChanged,
}: {
  projectId: string;
  canSuggest: boolean;
  suggestHint: string;
  /** What a suggestion costs, kept in sight before the click. */
  suggestCost: string;
  onSuggest: () => void;
  onChanged: () => void;
}) {
  const queryClient = useQueryClient();
  const key = ["offerings", projectId];
  const offerings = useQuery({
    queryKey: key,
    queryFn: () => api<{ offerings: Offering[] }>(`/api/v1/projects/${projectId}/offerings`),
  });
  const blank = { id: "", name: "", summary: "", terms: "", pages: "" };
  const [form, setForm] = useState<typeof blank | null>(null);
  const [error, setError] = useState("");
  const done = () => {
    setError("");
    setForm(null);
    void queryClient.invalidateQueries({ queryKey: key });
    // Directness of every question depends on the terms.
    void queryClient.invalidateQueries({ queryKey: ["questions", projectId] });
    void queryClient.invalidateQueries({ queryKey: ["pathways", projectId] });
    onChanged();
  };
  const fail = (err: unknown) => setError(err instanceof ApiError ? err.message : "Could not save the offering");
  const save = useMutation({
    mutationFn: (row: typeof blank) =>
      api(row.id ? `/api/v1/offerings/${row.id}` : `/api/v1/projects/${projectId}/offerings`, {
        method: row.id ? "PATCH" : "POST",
        body: JSON.stringify({
          name: row.name, summary: row.summary, terms: list(row.terms),
          page_urls: row.pages.split("\n").map((line) => line.trim()).filter(Boolean),
        }),
      }),
    onSuccess: done,
    onError: fail,
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/api/v1/offerings/${id}`, { method: "DELETE" }),
    onSuccess: done,
    onError: fail,
  });
  const rows = offerings.data?.offerings ?? [];

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (form?.name.trim()) save.mutate(form);
  }

  return (
    <section className="panel grid gap-3 p-5" aria-label="What you sell">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="flex items-center gap-1.5 text-base font-medium">
          What you sell
          <InfoTip label="About offerings">
            <p>Each offering has the everyday words customers use for it.</p>
            <p>A question that uses one of those words is <strong>adjacent</strong>. One that names neither you nor any of them is <strong>indirect</strong>.</p>
          </InfoTip>
        </h2>
        <div className="flex items-center gap-2">
          {suggestCost ? <span className="muted text-xs">{suggestCost}</span> : null}
          <Tooltip content={suggestHint}>
            <Button type="button" variant="outline" disabled={!canSuggest} onClick={onSuggest}><Sparkles aria-hidden />
              Suggest from my site
            </Button>
          </Tooltip>
          <Button type="button" variant="outline" onClick={() => setForm(blank)}><Plus aria-hidden />Add offering</Button>
        </div>
      </div>
      {error && !form ? <p role="alert" className="danger text-sm">{error}</p> : null}
      {offerings.isSuccess && rows.length === 0 ? (
        <p className="muted text-sm">No offerings yet. Without them, need-based questions cannot be written and adjacent cannot be told from indirect.</p>
      ) : null}
      {rows.length ? (
        <ul className="grid gap-2">
          {rows.map((row) => (
            <li key={row.id} className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--line)] pb-2 last:border-b-0 last:pb-0">
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium">
                  {row.name}
                  {row.origin === "suggested" ? <Tooltip content="Suggested from your home page. Edit or remove it if it is wrong."><span className="class-pill ml-2">Suggested</span></Tooltip> : null}
                </p>
                {row.summary ? <p className="muted text-sm">{row.summary}</p> : null}
                <p className="mt-1 flex flex-wrap items-center gap-1 text-xs">
                  <span className="muted">Customers call it:</span>
                  {row.terms.length
                    ? row.terms.map((term) => <span key={term} className="class-pill">{term}</span>)
                    : <span className="muted">no words yet</span>}
                </p>
                {row.page_urls.length ? <p className="muted mt-1 break-all text-xs">Pages: {row.page_urls.join(", ")}</p> : null}
              </div>
              <div className="whitespace-nowrap">
                <Button type="button" variant="ghost" size="sm" aria-label={`Edit offering: ${row.name}`}
                  onClick={() => setForm({ id: row.id, name: row.name, summary: row.summary, terms: row.terms.join(", "), pages: row.page_urls.join("\n") })}><Pencil aria-hidden />Edit</Button>
                <Button type="button" variant="ghost" size="sm" aria-label={`Remove offering: ${row.name}`} disabled={remove.isPending}
                  onClick={() => remove.mutate(row.id)}><Trash2 aria-hidden />Remove</Button>
              </div>
            </li>
          ))}
        </ul>
      ) : null}
      <Dialog open={Boolean(form)} onClose={() => { setForm(null); setError(""); }} labelledBy="offering-title" className="max-w-[560px] p-6">
        {form ? (
          <form onSubmit={onSubmit} className="grid gap-4">
            <div className="flex items-start justify-between gap-3">
              <DialogTitle id="offering-title" className="text-xl font-medium tracking-[-0.02em]">{form.id ? "Edit offering" : "Add offering"}</DialogTitle>
              <DialogClose className={buttonVariants({ variant: "ghost", size: "icon-sm", className: "icon-plain" })} aria-label="Close"><X aria-hidden /></DialogClose>
            </div>
            <label className="text-[13px] font-medium">
              Name
              <input className={INPUT} autoFocus value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} placeholder="Bread flour" />
            </label>
            <label className="text-[13px] font-medium">
              What it is, in a sentence
              <input className={INPUT} value={form.summary} onChange={(event) => setForm({ ...form, summary: event.target.value })} placeholder="Unbleached flour for home bakers" />
            </label>
            <label className="text-[13px] font-medium">
              What customers call this kind of thing, separated by commas
              <input className={INPUT} value={form.terms} onChange={(event) => setForm({ ...form, terms: event.target.value })} placeholder="bread flour, flour" />
            </label>
            <label className="text-[13px] font-medium">
              Pages on your site about it, one URL per line (optional)
              <textarea className="mt-1.5 min-h-16 w-full rounded-lg border bg-[var(--surface)] px-3 py-2 text-sm" value={form.pages}
                onChange={(event) => setForm({ ...form, pages: event.target.value })} placeholder="https://example.com/bread-flour" />
            </label>
            {error ? <p role="alert" className="danger text-sm">{error}</p> : null}
            <div className="flex justify-end gap-2">
              <Button type="button" variant="secondary" onClick={() => { setForm(null); setError(""); }}><X aria-hidden />Cancel</Button>
              <Button type="submit" variant="default" disabled={!form.name.trim() || save.isPending}>{form.id ? <Check aria-hidden /> : <Plus aria-hidden />}{form.id ? "Save offering" : "Add offering"}</Button>
            </div>
          </form>
        ) : null}
      </Dialog>
    </section>
  );
}

type Filter = "all" | "seeded" | "generated";
const FILTERS: { key: Filter; label: string }[] = [
  { key: "all", label: "All" },
  { key: "seeded", label: "From your site" },
  { key: "generated", label: "From a need" },
];

function Candidates({
  projectId, overview, onReviewed,
}: {
  projectId: string;
  overview: DiscoverOverview | undefined;
  onReviewed: () => void;
}) {
  const queryClient = useQueryClient();
  const [filter, setFilter] = useState<Filter>("all");
  const [active, setActive] = useState(0);
  const [error, setError] = useState("");
  const [announce, setAnnounce] = useState("");
  const [confirmAll, setConfirmAll] = useState(false);
  const items = useRef<(HTMLLIElement | null)[]>([]);

  const candidates = useQuery({
    queryKey: ["candidates", projectId, "candidate"],
    queryFn: () => api<{ candidates: Candidate[] }>(`/api/v1/projects/${projectId}/candidates`),
  });
  const rejected = useQuery({
    queryKey: ["candidates", projectId, "rejected"],
    enabled: Boolean(overview?.rejected),
    queryFn: () => api<{ candidates: Candidate[] }>(`/api/v1/projects/${projectId}/candidates?status=rejected`),
  });

  const review = useMutation({
    mutationFn: (input: { ids: string[]; decision: "accept" | "reject" | "reopen"; text: string }) =>
      api(`/api/v1/projects/${projectId}/candidates/review`, {
        method: "POST", body: JSON.stringify({ question_ids: input.ids, decision: input.decision }),
      }),
    onSuccess: (_, input) => {
      setError("");
      setConfirmAll(false);
      setAnnounce(`${input.decision === "accept" ? "Accepted" : input.decision === "reject" ? "Rejected" : "Put back"}: ${input.text}`);
      void queryClient.invalidateQueries({ queryKey: ["questions", projectId] });
      void queryClient.invalidateQueries({ queryKey: ["home", projectId] });
      onReviewed();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not save the decision"),
  });

  const all = candidates.data?.candidates ?? [];
  const rows = filter === "all" ? all : all.filter((row) => row.origin === filter);
  const current = Math.min(active, Math.max(rows.length - 1, 0));
  const decide = (row: Candidate, decision: "accept" | "reject") => review.mutate({ ids: [row.id], decision, text: row.text });

  function move(to: number) {
    const next = Math.max(0, Math.min(rows.length - 1, to));
    setActive(next);
    items.current[next]?.scrollIntoView({ block: "nearest" });
  }

  // Single-key shortcuts work only while the list itself has focus, never while typing elsewhere.
  function onKeyDown(event: KeyboardEvent<HTMLUListElement>) {
    if (event.target !== event.currentTarget || event.ctrlKey || event.metaKey || event.altKey || !rows.length) return;
    const key = event.key.toLowerCase();
    if (key === "j" || event.key === "ArrowDown") move(current + 1);
    else if (key === "k" || event.key === "ArrowUp") move(current - 1);
    else if (key === "a" && !review.isPending) decide(rows[current], "accept");
    else if (key === "r" && !review.isPending) decide(rows[current], "reject");
    else return;
    event.preventDefault();
  }

  return (
    <section className="panel grid gap-3 p-5" aria-label="Candidates">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="flex items-center gap-1.5 text-base font-medium">
          Candidates{overview ? ` (${overview.candidates})` : ""}
          <InfoTip label="About candidates">
            <p>Accepted questions move to <Link className="link" to={`/projects/${projectId}/questions`}>Questions</Link> and are observed from then on.</p>
            <p>A rejected one is not proposed again, in these words or in others.</p>
            <p className="muted">Keyboard: click the list, then J and K move, A accepts, R rejects.</p>
          </InfoTip>
        </h2>
        <div className="segmented" role="group" aria-label="Where candidates came from">
          {FILTERS.map((option) => (
            <Tooltip key={option.key} content={option.key === "all" ? null : ORIGIN_HINT[option.key]}>
              <button type="button" aria-pressed={filter === option.key} onClick={() => { setFilter(option.key); setActive(0); setConfirmAll(false); }}>
                {option.label}{option.key !== "all" && overview?.candidates_by_origin[option.key] ? ` ${overview.candidates_by_origin[option.key]}` : ""}
              </button>
            </Tooltip>
          ))}
        </div>
      </div>
      {overview && !overview.has_offering_terms && all.length ? (
        <p className="notice rounded-lg text-sm">
          Direct, adjacent and indirect cannot be told apart yet: no offering has the words customers use for it.
        </p>
      ) : null}
      {error ? <p role="alert" className="danger text-sm">{error}</p> : null}
      <p className="sr-only" role="status" aria-live="polite">{announce}</p>
      {candidates.isPending ? <p className="muted text-sm">Loading…</p> : null}
      {candidates.isSuccess && rows.length === 0 ? (
        <p className="muted text-sm">
          {all.length ? "No candidates from this source." : "No candidates. Use “Find questions and needs” above, or add your own on the Questions page."}
        </p>
      ) : null}
      {rows.length ? (
        <>
          <p className="sr-only" id="candidate-keys">
            J and K move, A accepts, R rejects.
          </p>
          <ul
            className="candidate-list"
            tabIndex={0}
            aria-label="Candidate questions"
            aria-describedby="candidate-keys"
            onKeyDown={onKeyDown}
          >
            {rows.map((row, index) => (
              <li
                key={row.id}
                ref={(node) => { items.current[index] = node; }}
                className="candidate"
                aria-current={index === current ? "true" : undefined}
                onClick={() => setActive(index)}
              >
                <div className="min-w-0 flex-1">
                  <p className="text-sm">{row.text}</p>
                  <p className="mt-1 flex flex-wrap items-center gap-1 text-xs">
                    <Tooltip content={ORIGIN_HINT[row.origin]}>
                      <span className="class-pill">{ORIGIN_LABEL[row.origin] ?? row.origin}</span>
                    </Tooltip>
                    {row.directness ? (
                      <Tooltip content={DIRECTNESS_HINT[row.directness]}>
                        <span className={`class-pill directness-${row.directness}`}>{DIRECTNESS_LABEL[row.directness]}</span>
                      </Tooltip>
                    ) : null}
                    {row.need ? <span className="muted">Need: {row.need.text}</span> : null}
                    {!row.need && row.suggested_need ? (
                      <span className="muted inline-flex items-center gap-1">
                        Suggested need: {row.suggested_need.text}
                        <InfoTip label="About the suggested need">
                          <p>This question was read off your site, so it was not written for a need. A model proposed this one.</p>
                          <p>Accepting the question accepts the need with it. You can change it afterwards by editing the question on the Questions page.</p>
                        </InfoTip>
                      </span>
                    ) : null}
                  </p>
                </div>
                <div className="flex shrink-0 gap-2">
                  <Button type="button" variant="tinted" size="sm" disabled={review.isPending} aria-label={`Accept: ${row.text}`} onClick={() => decide(row, "accept")}><Check aria-hidden className="text-[var(--success)]" />Accept</Button>
                  <Button type="button" variant="secondary" size="sm" disabled={review.isPending} aria-label={`Reject: ${row.text}`} onClick={() => decide(row, "reject")}><X aria-hidden />Reject</Button>
                </div>
              </li>
            ))}
          </ul>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            {confirmAll ? (
              <>
                <span>Reject {rows.length === 1 ? "this candidate" : `all ${rows.length} shown`}? You can put them back from Rejected.</span>
                <Button type="button" variant="destructive" size="sm" disabled={review.isPending}
                  onClick={() => review.mutate({ ids: rows.map((row) => row.id), decision: "reject", text: plural(rows.length, "candidate") })}><X aria-hidden />
                  Yes, reject {rows.length}
                </Button>
                <Button type="button" variant="ghost" size="sm" onClick={() => setConfirmAll(false)}><X aria-hidden />Cancel</Button>
              </>
            ) : (
              <Button type="button" variant="ghost" size="sm" onClick={() => setConfirmAll(true)}><X aria-hidden />
                Reject all {rows.length} shown
              </Button>
            )}
          </div>
        </>
      ) : null}
      {overview?.rejected ? (
        <details className="text-sm">
          <summary className="muted cursor-pointer">Rejected ({overview.rejected})</summary>
          <ul className="mt-2 grid gap-1">
            {(rejected.data?.candidates ?? []).map((row) => (
              <li key={row.id} className="flex flex-wrap items-center justify-between gap-3">
                <span className="min-w-0 flex-1">{row.text}</span>
                <Button type="button" variant="ghost" size="sm" disabled={review.isPending} aria-label={`Put back: ${row.text}`}
                  onClick={() => review.mutate({ ids: [row.id], decision: "reopen", text: row.text })}><Undo2 aria-hidden />Put back</Button>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </section>
  );
}
