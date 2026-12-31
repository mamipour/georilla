import { useQuery } from "@tanstack/react-query";
import { Check, ChevronDown, ChevronRight, X } from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Link } from "react-router";
import { api } from "@/api/client";
import { Button, buttonVariants } from "@/components/Button";
import { Dialog, DialogClose, DialogTitle } from "@/components/Dialog";
import { InfoTip } from "@/components/Tooltip";
import {
  isAddress, JUDGED_ON_TEXT, reachText, useSuggestions,
  type Goal, type GoalBody, type GoalKind, type PageListing, type Reach, type SuggestedPage,
} from "@/features/changes/goals";
import { dateText } from "@/lib/dates";

/** One form for the three things a person does to a page in a change: improve a page of their
 *  own, get a mention on someone else's, or publish a new one. It is laid out in the order an
 *  engine meets a page: which page, how it reads in search results, and which searches show it. */

export type Seed = { kind: GoalKind; url?: string; title?: string; questionIds?: readonly string[] };
type Asked = { id: string; text: string };

const TITLE: Record<GoalKind, string> = {
  own: "Improve one of your pages",
  other: "Get mentioned on another site",
  new: "Publish a new page",
};
const HELP: Record<GoalKind, string> = {
  own: "Change how your page reads in search results, and its text if you like. The engine decides mostly from the listing.",
  other: "Test what would change if a page the engines already cite said something about you.",
  new: "The engine reads your text at an address that does not exist yet, and finds it in its search results.",
};
const INPUT = "h-9 w-full rounded-lg border bg-[var(--surface)] px-3 text-sm";
const AREA = "w-full rounded-lg border bg-[var(--surface)] px-3 py-2 text-sm";
const SHOWN = 5;

function about(page: SuggestedPage, asked: Set<string>): string {
  const on = page.question_ids.filter((id) => asked.has(id)).length;
  const scope = !asked.size || !on ? "" : asked.size === 1 ? ", for your question" : `, for ${on} of your ${asked.size} questions`;
  if (page.cited_runs) return `cited in ${page.cited_runs} answer${page.cited_runs === 1 ? "" : "s"}${scope}`;
  return page.last_seen ? `found, not cited${scope}` : "listed on your offering";
}

type Tab = Reach | "all";

/** Step 1: a short list of the pages that fit, most cited for the ticked questions first. */
function PageList({
  kind, pages, asked, picked, seedUrl, onPick, projectId,
}: {
  kind: "own" | "other";
  pages: SuggestedPage[];
  asked: Set<string>;
  picked: string;
  /** The page the form was opened for, if any: the list opens where it is. */
  seedUrl?: string;
  onPick: (page: SuggestedPage) => void;
  projectId: string;
}) {
  const [tab, setTab] = useState<Tab | null>(null);
  const [all, setAll] = useState(false);
  const [filter, setFilter] = useState("");
  const name = useId();

  const fitting = useMemo(() => {
    const mine = pages.filter((page) => (kind === "own" ? page.domain_class === "own" : page.domain_class === "third_party"));
    // Only pages cited for the questions under test, unless none is: then every page.
    const scoped = asked.size ? mine.filter((page) => page.question_ids.some((id) => asked.has(id))) : mine;
    const listed = kind === "own" || !scoped.length ? mine : scoped;
    const weight = (page: SuggestedPage) => page.question_ids.filter((id) => asked.has(id)).length;
    return [...listed].sort((a, b) => weight(b) - weight(a) || b.cited_runs - a.cited_runs || a.url.localeCompare(b.url));
  }, [pages, kind, asked]);

  const counts = { post: 0, ask: 0, all: fitting.length };
  for (const page of fitting) if (page.reach === "post" || page.reach === "ask") counts[page.reach] += 1;
  const unsorted = fitting.filter((page) => !page.reach).length;
  const seeded = seedUrl ? fitting.find((page) => page.url === seedUrl) : undefined;
  const current: Tab = tab ?? (
    seeded ? (seeded.reach === "ask" || seeded.reach === "post" ? seeded.reach : "all")
      : counts.ask ? "ask" : counts.post ? "post" : "all"
  );
  const inTab = kind === "own" || current === "all" ? fitting : fitting.filter((page) => page.reach === current);
  const words = filter.trim().toLowerCase();
  const matching = words ? inTab.filter((page) => `${page.title} ${page.url}`.toLowerCase().includes(words)) : inTab;
  const top = all ? matching : matching.slice(0, SHOWN);
  // The picked page stays in sight when it is further down than the short list goes.
  const hidden = matching.find((page) => page.url === picked && !top.includes(page));
  const shown = hidden ? [...top, hidden] : top;

  if (!fitting.length) {
    return (
      <p className="muted text-sm">
        {kind === "own"
          ? "No page of yours is known yet. Type its address below."
          : "No answer has cited another site's page yet. Type an address below, or observe your questions first."}
      </p>
    );
  }
  return (
    <div className="grid gap-2">
      {kind === "other" ? (
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Which sites">
          {([["ask", "Can ask"], ["post", "Can post yourself"], ["all", "All"]] as const).map(([key, label]) => (
            <button
              key={key} type="button" aria-pressed={current === key}
              className={`goal-tab${current === key ? " goal-tab-on" : ""}`}
              onClick={() => { setTab(key); setAll(false); }}
            >
              {label} <span className="muted">{counts[key]}</span>
            </button>
          ))}
          <InfoTip label="About these lists">
            <p>These are pages real engines cited{asked.size ? " for the questions ticked in this experiment" : ""}.</p>
            <p><strong className="font-medium">Can ask:</strong> a person or a small team runs the site.</p>
            <p><strong className="font-medium">Can post yourself:</strong> anyone can write there.</p>
            <p>“All” also lists sites that are out of reach and sites nothing has sorted yet.</p>
          </InfoTip>
        </div>
      ) : null}
      {all ? (
        <input className={INPUT} value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filter by title or address" aria-label="Filter pages" />
      ) : null}
      <div className={`goal-pages${all ? " goal-pages-all" : ""}`} role="radiogroup" aria-label="Pages">
        {shown.map((page) => (
          <div key={page.url}>
            <label className={`goal-page${picked === page.url ? " goal-page-on" : ""}`}>
              <input type="radio" name={name} className="mt-1" checked={picked === page.url} onChange={() => onPick(page)} />
              <span className="grid min-w-0 flex-1 gap-0.5">
                <span className="flex items-baseline justify-between gap-3">
                  <span className="min-w-0 truncate font-medium">{page.title || page.url}</span>
                  {kind === "other" ? <span className={`reach reach-${page.reach ?? "none"} shrink-0`}>{reachText(page.reach)}</span> : null}
                </span>
                <span className="muted truncate text-xs">{page.host} · {about(page, asked)}</span>
              </span>
            </label>
          </div>
        ))}
        {!shown.length ? <p className="muted px-2 py-3 text-sm">Nothing matches.</p> : null}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-[13px]">
        {matching.length > SHOWN ? (
          <button type="button" className="link" onClick={() => { setAll(!all); setFilter(""); }}>
            {all ? "Show fewer" : `Show all ${matching.length}`}
          </button>
        ) : <span />}
        {kind === "other" && unsorted ? (
          <span className="muted">
            {unsorted} not sorted yet. <Link className="link" to={`/projects/${projectId}/sources`} target="_blank">Sort them on Sources</Link>
          </span>
        ) : null}
      </div>
    </div>
  );
}

const NOW_SOURCE: Record<PageListing["source"], string> = {
  search: "as the test's search lists it",
  page: "read from the page",
  none: "could not be read",
};

export function GoalDialog({
  projectId, open, seed, goal, questions, askedIds, pending, error, onSave, onClose,
}: {
  projectId: string;
  open: boolean;
  /** A new goal of this kind, with a page already chosen when it was opened for one. */
  seed: Seed | null;
  /** An existing goal to edit, in place of `seed`. */
  goal: Goal | null;
  questions: Asked[];
  /** The questions ticked in the experiment. Empty on a change that has none yet. */
  askedIds: readonly string[];
  pending: boolean;
  error: string;
  onSave: (body: GoalBody) => void;
  onClose: () => void;
}) {
  const kind: GoalKind = goal?.kind ?? seed?.kind ?? "own";
  const editing = Boolean(goal);
  const suggestions = useSuggestions(projectId, open).data;
  const asked = useMemo(() => new Set(askedIds), [askedIds]);
  // A result added by hand, or drafted from a pathway, is matched by topic. A topic that is one of
  // the questions is that question; any other cannot be kept by this form.
  const topics = useMemo(() => {
    const byText = new Map(questions.map((q) => [q.text.trim().toLowerCase(), q.id]));
    const all = goal?.topics ?? [];
    return {
      all,
      ids: all.map((topic) => byText.get(topic.trim().toLowerCase())).filter((id): id is string => Boolean(id)),
      loose: all.filter((topic) => !byText.has(topic.trim().toLowerCase())),
    };
  }, [goal, questions]);
  // The questions offered: the ones ticked in the experiment, and any the goal already has.
  const offered = useMemo(() => {
    const kept = new Set([...(goal?.question_ids ?? []), ...topics.ids]);
    return asked.size ? questions.filter((q) => asked.has(q.id) || kept.has(q.id)) : questions;
  }, [questions, asked, goal, topics.ids]);

  const [url, setUrl] = useState(goal?.url ?? seed?.url ?? "");
  // The address the page is read at. A picked page is read at once; a typed one when the typing stops.
  const [readUrl, setReadUrl] = useState((goal?.url ?? seed?.url ?? "").trim());
  useEffect(() => {
    const next = url.trim();
    if (next === readUrl) return;
    const timer = setTimeout(() => setReadUrl(next), 600);
    return () => clearTimeout(timer);
  }, [url, readUrl]);
  const [sentence, setSentence] = useState("");
  const [title, setTitle] = useState(goal?.listing?.title ?? "");
  const [snippet, setSnippet] = useState(goal?.listing?.snippet ?? "");
  // Until the person types in a field, it follows what it is derived from.
  const [touched, setTouched] = useState({ title: editing, snippet: editing, prompt: editing, results: editing, sides: editing, questions: editing });
  const [prompt, setPrompt] = useState(goal?.page_prompt ?? "");
  // A mention changes the page's text too, so that part is open: what it costs is on show.
  const [pageOpen, setPageOpen] = useState(Boolean(goal?.page_prompt) || kind === "other");
  const [inResults, setInResults] = useState(goal?.in_results ?? kind === "new");
  const [bothSides, setBothSides] = useState(goal?.both_sides ?? kind === "other");
  const [position, setPosition] = useState(goal?.position ?? 1);
  const [chosen, setChosen] = useState<Set<string>>(new Set(goal?.question_ids ?? []));
  const [pageTitle, setPageTitle] = useState(goal?.new_page?.title ?? "");
  const [content, setContent] = useState(goal?.new_page?.content ?? "");
  const [problem, setProblem] = useState("");

  const page = suggestions?.pages.find((found) => found.url === url) ?? null;
  const known = kind !== "new" && isAddress(readUrl);
  // How the page reads today, and whether the test's own search returns it for the ticked questions.
  const read = useQuery({
    queryKey: ["page-listing", projectId, readUrl, askedIds.join(",")],
    enabled: open && known,
    staleTime: 5 * 60_000,
    retry: false,
    queryFn: () => api<PageListing>(`/api/v1/projects/${projectId}/page-listing`, {
      method: "POST", body: JSON.stringify({ url: readUrl, question_ids: askedIds }),
    }),
  });
  const now = useMemo(
    () => (goal?.today ? { title: goal.today.title, snippet: goal.today.snippet } : read.data ? { title: read.data.title, snippet: read.data.snippet } : null),
    [goal, read.data],
  );
  const inTestSearch = read.data?.in_test_search ?? false;
  const seen = Boolean(page?.last_seen);

  // The fields a person has not typed in follow the page that was picked.
  useEffect(() => {
    if (!now) return;
    if (!touched.title) setTitle(now.title);
    if (!touched.snippet) setSnippet(kind === "other" && sentence.trim() ? `${sentence.trim()} ${now.snippet}`.trim() : now.snippet);
  }, [now, sentence, kind, touched.title, touched.snippet]);
  useEffect(() => {
    if (kind === "other" && !touched.prompt) setPrompt(sentence.trim() ? `Add this sentence near the top of the page: “${sentence.trim()}”` : "");
  }, [sentence, kind, touched.prompt]);
  useEffect(() => {
    if (kind === "new" || !read.data) return;
    if (!touched.results) setInResults(!read.data.in_test_search);
  }, [read.data, kind, touched.results]);
  useEffect(() => {
    if (kind === "own" && !touched.sides) setBothSides(seen);
  }, [kind, seen, touched.sides]);
  useEffect(() => {
    if (touched.questions) return;
    const cited = new Set(page?.question_ids ?? seed?.questionIds ?? []);
    const fitting = offered.filter((q) => cited.has(q.id));
    setChosen(new Set((kind === "other" && fitting.length ? fitting : offered).map((q) => q.id)));
  }, [page, offered, kind, seed, touched.questions]);

  // A topic that is one of the questions is ticked as that question, once the questions are known.
  const mapped = useRef(false);
  useEffect(() => {
    if (mapped.current || !topics.ids.length) return;
    mapped.current = true;
    setChosen((current) => new Set([...current, ...topics.ids]));
  }, [topics.ids]);

  function pick(found: SuggestedPage) {
    setUrl(found.url);
    setReadUrl(found.url.trim());
    setProblem("");
  }

  function toggle(id: string) {
    setTouched((current) => ({ ...current, questions: true }));
    setChosen((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  const reworded = Boolean(now) && (title.trim() !== (now?.title ?? "").trim() || snippet.trim() !== (now?.snippet ?? "").trim());
  const sides = kind !== "new" && inResults && bothSides;
  const judged = kind === "other" ? "mention_rate" : "visibility_share";

  function submit() {
    if (!isAddress(url)) return setProblem(kind === "new" ? "Give the new page an address that starts with https://." : "Pick a page, or type its address starting with https://.");
    if (kind === "new" && !content.trim()) return setProblem("Write the page's text.");
    if (inResults && !chosen.size) return setProblem("Tick at least one question to show the page for.");
    if (kind !== "new" && !inResults && !title.trim() && !snippet.trim() && !prompt.trim()) return setProblem("Nothing is changed yet. Reword the listing or describe a change to the page.");
    if (sides && !reworded && !prompt.trim()) {
      return setProblem("Both sides would read the same. Reword the listing, or untick “It is in real search results today” to test being found.");
    }
    setProblem("");
    onSave({
      url: url.trim(),
      listing: { title: title.trim(), snippet: snippet.trim() },
      today: { title: now?.title ?? "", snippet: now?.snippet ?? "" },
      in_results: inResults,
      both_sides: sides,
      question_ids: questions.filter((q) => chosen.has(q.id)).map((q) => q.id),
      position,
      page_prompt: kind === "new" ? "" : prompt.trim(),
      new_page: kind === "new" ? { title: pageTitle.trim() || title.trim(), content } : null,
    });
  }

  // The steps are numbered as they are shown: only a mention has the "what would it say" step.
  const steps = kind === "other" ? { page: 1, reads: 3, shows: 4 } : { page: 1, reads: 2, shows: 3 };

  return (
    <Dialog open={open} onClose={onClose} labelledBy="goal-title" className="max-w-[720px] p-6">
      <form
        className="grid gap-5"
        onSubmit={(event) => { event.preventDefault(); event.stopPropagation(); submit(); }}
        aria-label={TITLE[kind]}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="grid gap-1">
            <DialogTitle id="goal-title" className="text-xl font-medium tracking-[-0.02em]">{editing ? `Edit: ${TITLE[kind].toLowerCase()}` : TITLE[kind]}</DialogTitle>
            <p className="muted text-sm">{HELP[kind]}</p>
          </div>
          <DialogClose className={buttonVariants({ variant: "ghost", size: "icon-sm", className: "icon-plain" })} aria-label="Close"><X aria-hidden /></DialogClose>
        </div>

        {/* Which page */}
        <section className="goal-step" aria-label="The page">
          <h3 className="goal-step-title"><span className="goal-step-n">{steps.page}</span>{kind === "new" ? "The new page" : editing ? "The page" : "Pick a page"}</h3>
          {kind === "new" ? (
            <div className="grid gap-3">
              <label className="grid gap-1 text-[13px] font-medium">
                Address
                <input className={INPUT} value={url} disabled={editing} onChange={(e) => setUrl(e.target.value)} placeholder={suggestions?.site ? `${suggestions.site}/a-new-page` : "https://example.com/a-new-page"} />
              </label>
              <label className="grid gap-1 text-[13px] font-medium">
                Title
                <input className={INPUT} value={pageTitle} onChange={(e) => setPageTitle(e.target.value)} />
              </label>
              <label className="grid gap-1 text-[13px] font-medium">
                Page text
                <textarea className={`${AREA} min-h-32`} value={content} onChange={(e) => setContent(e.target.value)} />
              </label>
            </div>
          ) : editing ? (
            <p className="break-all text-sm"><a className="link" href={url} target="_blank" rel="noreferrer">{url}</a></p>
          ) : (
            <div className="grid gap-3">
              <PageList kind={kind} pages={suggestions?.pages ?? []} asked={asked} picked={url} seedUrl={seed?.url} onPick={pick} projectId={projectId} />
              <label className="grid gap-1 text-[13px] font-medium">
                Or type an address
                <input className={INPUT} value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://example.com/page" />
              </label>
            </div>
          )}
        </section>

        {kind === "other" ? (
          <section className="goal-step" aria-label="What it would say">
            <h3 className="goal-step-title"><span className="goal-step-n">2</span>What would it say about you?</h3>
            <label className="grid gap-1 text-[13px] font-medium">
              One sentence you would ask the owner to add
              <textarea
                className={`${AREA} min-h-16`} value={sentence} onChange={(e) => setSentence(e.target.value)}
                placeholder={editing ? "Leave empty to keep the listing below as it is." : "Say what you offer in the words of the question."}
              />
            </label>
          </section>
        ) : null}

        {/* How it reads in results */}
        <section className="goal-step" aria-label="What the engine reads">
          <h3 className="goal-step-title">
            <span className="goal-step-n">{steps.reads}</span>What the engine reads
            <InfoTip label="About the listing">
              <p>An engine mostly decides from the title and snippet in its search results. It opens the page far less often.</p>
              <p>The text on the right is your prediction of how the listing would read after the change. A search engine writes the real one from the page.</p>
            </InfoTip>
          </h3>
          {kind === "new" ? (
            <div className="grid gap-3">
              <label className="grid gap-1 text-[13px] font-medium">Title in the results<input className={INPUT} value={title} onChange={(e) => { setTitle(e.target.value); setTouched((c) => ({ ...c, title: true })); }} placeholder={pageTitle} /></label>
              <label className="grid gap-1 text-[13px] font-medium">Snippet in the results<textarea className={`${AREA} min-h-16`} value={snippet} onChange={(e) => { setSnippet(e.target.value); setTouched((c) => ({ ...c, snippet: true })); }} /></label>
            </div>
          ) : !known ? (
            <p className="muted text-sm">Pick a page to see how it is listed today.</p>
          ) : (
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="goal-now" role="group" aria-label="How it reads now">
                <p className="goal-side">Now{read.data ? <span className="muted font-normal"> · {NOW_SOURCE[read.data.source]}{read.data.source === "search" && read.data.seen_at ? ` on ${dateText(read.data.seen_at)}` : ""}</span> : null}</p>
                {read.isFetching && !now ? <p className="muted text-sm" role="status">Reading the page…</p> : null}
                {now ? (
                  <>
                    <p className="goal-result-title">{now.title || url}</p>
                    <p className="text-sm">{now.snippet || <span className="muted">No snippet.</span>}</p>
                  </>
                ) : null}
                {read.isError ? <p className="muted text-sm">The page could not be read.</p> : null}
                {read.data && !read.data.snippet ? (
                  <p className="notice text-[13px]">
                    The page could not be read, so its snippet today is not known. Type how it reads on the right, then your change, or the two sides will differ by more than your change.
                  </p>
                ) : null}
              </div>
              <div className="grid content-start gap-2" role="group" aria-label="How it would read">
                <p className="goal-side">After</p>
                <label className="grid gap-1 text-[13px]">
                  <span className="sr-only">Title after the change</span>
                  <input className={INPUT} value={title} onChange={(e) => { setTitle(e.target.value); setTouched((c) => ({ ...c, title: true })); }} aria-label="Title after the change" />
                </label>
                <textarea
                  className={`${AREA} min-h-24`} value={snippet} aria-label="Snippet after the change"
                  onChange={(e) => { setSnippet(e.target.value); setTouched((c) => ({ ...c, snippet: true })); }}
                />
              </div>
            </div>
          )}
          {kind !== "new" ? (
            <div className="grid gap-2">
              <button type="button" className="goal-more" aria-expanded={pageOpen} onClick={() => setPageOpen(!pageOpen)}>
                {pageOpen ? <ChevronDown aria-hidden size={14} /> : <ChevronRight aria-hidden size={14} />}Also change the page text
              </button>
              {pageOpen ? (
                <label className="grid gap-1 text-[13px] font-medium">
                  What to change on the page
                  <textarea
                    className={`${AREA} min-h-20`} value={prompt} placeholder="Add a short paragraph near the top that answers the question directly."
                    onChange={(e) => { setPrompt(e.target.value); setTouched((c) => ({ ...c, prompt: true })); }}
                  />
                  <span className="muted font-normal">Applied by one model call the first time a run opens the page. That is rare, so the listing above matters more.</span>
                </label>
              ) : null}
            </div>
          ) : null}
        </section>

        {/* Which searches show it */}
        <section className="goal-step" aria-label="Where it shows">
          <h3 className="goal-step-title"><span className="goal-step-n">{steps.shows}</span>Where it shows in the results</h3>
          {kind !== "new" ? (
            <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" className="mt-1" checked={inResults} onChange={(e) => { setInResults(e.target.checked); setTouched((c) => ({ ...c, results: true })); }} />
              <span>
                Add it to the results
                <span className="muted block text-[13px]">
                  {!known ? "Pick a page first."
                    : inTestSearch ? `The test's own search already returns this page${read.data?.asked ? " for the ticked questions" : ""}, so the new wording applies wherever it appears. Adding it is not needed.`
                    : read.data?.found_for ? `The test's own search has returned this page for ${read.data.found_for} of your ${read.data.asked} questions. Without this, the change would not be seen for the rest.`
                    : "The test's own search has not returned this page for your questions. Without this, the change may never be seen."}
                </span>
              </span>
            </label>
          ) : null}
          {topics.all.length ? (
            <p className="notice text-[13px]">
              It is shown now for searches about {topics.all.map((topic) => `“${topic}”`).join(", ")}. Saving here shows it while the ticked questions are answered instead.
              {topics.loose.length
                ? ` ${topics.loose.map((topic) => `“${topic}”`).join(", ")} ${topics.loose.length === 1 ? "is" : "are"} not among your questions: to keep ${topics.loose.length === 1 ? "that search" : "those searches"}, close this and edit under “Advanced: show every edit”.`
                : ""}
            </p>
          ) : null}
          {inResults ? (
            <div className="grid gap-3">
              <div className="grid gap-1.5">
                <span className="text-[13px] font-medium">While answering</span>
                {offered.length ? (
                  <ul className="flex flex-wrap gap-1.5" aria-label="Questions">
                    {offered.map((q) => (
                      <li key={q.id}>
                        <label className={`goal-chip${chosen.has(q.id) ? " goal-chip-on" : ""}`}>
                          <input type="checkbox" className="sr-only" checked={chosen.has(q.id)} onChange={() => toggle(q.id)} />
                          {chosen.has(q.id) ? <Check aria-hidden size={13} /> : null}<span className="min-w-0 truncate">{q.text}</span>
                        </label>
                      </li>
                    ))}
                  </ul>
                ) : <p className="muted text-sm">The project has no accepted questions yet.</p>}
              </div>
              <div className="flex flex-wrap items-start gap-x-6 gap-y-3">
                <label className="grid gap-1 text-[13px] font-medium">
                  Position
                  <input type="number" min={1} max={20} className={`${INPUT} w-24`} value={position} onChange={(e) => setPosition(Number(e.target.value) || 1)} />
                </label>
                {kind !== "new" ? (
                  <label className="flex min-w-0 flex-1 basis-64 items-start gap-2 text-sm">
                    <input type="checkbox" className="mt-1" checked={bothSides} onChange={(e) => { setBothSides(e.target.checked); setTouched((c) => ({ ...c, sides: true })); }} />
                    <span>
                      It is in real search results today
                      <span className="muted block text-[13px]">
                        {bothSides
                          ? "Both sides show the page: as it reads today on one, with your wording on the other. The test measures the wording."
                          : "Only the changed side shows the page. The test measures being found as well as the wording."}
                      </span>
                    </span>
                  </label>
                ) : null}
              </div>
            </div>
          ) : null}
        </section>

        <p className="muted text-[13px]">
          {kind === "other"
            ? `An experiment with only this kind of change is judged on ${JUDGED_ON_TEXT[judged]}: a mention on someone else's page cannot make an engine cite yours.`
            : `Judged on ${JUDGED_ON_TEXT[judged]}.`}
        </p>
        {problem || error ? <p role="alert" className="danger text-sm">{problem || error}</p> : null}
        <div className="flex gap-2">
          <Button type="submit" variant="default" busy={pending}><Check aria-hidden />{editing ? "Save" : "Add to the change"}</Button>
          <Button type="button" variant="secondary" onClick={onClose}>Cancel</Button>
        </div>
      </form>
    </Dialog>
  );
}
