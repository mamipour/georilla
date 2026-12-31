import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";

/** A goal is everything a change does to one page: put it in the results, reword its listing,
 *  change its text, or publish it. The server reads goals off the change's rules, so rules
 *  drafted from a pathway or added one at a time under "Advanced" are goals too. */

export type GoalKind = "own" | "other" | "new";

export type Listing = { title: string; snippet: string };

export type Goal = {
  url: string;
  host: string;
  kind: GoalKind;
  /** How the page reads in results with the change. */
  listing: Listing | null;
  /** How it reads there today, when the change shows it on both sides. */
  today: Listing | null;
  in_results: boolean;
  both_sides: boolean;
  question_ids: string[];
  /** Topics of results that are not tied to a question (added under "Advanced"). */
  topics: string[];
  position: number;
  page_prompt: string;
  new_page: { title: string; content: string } | null;
  rules: { injections: string[]; override: string | null; page_patch: string | null; mock_page: string | null };
};

export type GoalBody = {
  url: string;
  listing: Listing;
  today: Listing;
  in_results: boolean;
  both_sides: boolean;
  question_ids: string[];
  position: number;
  page_prompt: string;
  new_page: { title: string; content: string } | null;
};

/** How a page is listed in search results today, and where that was read. */
export type PageListing = {
  url: string;
  title: string;
  snippet: string;
  source: "search" | "page" | "none";
  seen_at: string | null;
  /** Whether a change to the listing alone would be seen: the test's own search returns the page for every question asked about. */
  in_test_search: boolean;
  /** Of the questions asked about, how many the test's own search returned the page for. Null when none was asked about. */
  found_for: number | null;
  asked: number;
  error: string | null;
};

/** A page a change could be about: one real engines cited, or one of the project's own. */
export type SuggestedPage = {
  url: string;
  title: string;
  host: string;
  domain_class: "own" | "competitor" | "third_party";
  cited_runs: number;
  last_seen: string | null;
  /** The questions whose answers cited it; for a page of your own, the ones it was shown for. */
  question_ids: string[];
  reach: Reach | null;
  listing: { title: string; snippet: string; seen_at: string } | null;
};

export type Suggestions = { site: string; pages: SuggestedPage[] };

export type Reach = "post" | "ask" | "no" | "rival";

export const REACH_LABEL: Record<Reach, string> = {
  post: "Can post yourself", ask: "Can ask", no: "Out of reach", rival: "Sells a rival product",
};
export const NOT_SORTED = "Not sorted";

export const REACH_HINT: Record<Reach, string> = {
  post: "Anyone can write there: a forum, a question and answer site, a social network.",
  ask: "A person or a small team runs it and could be asked to add a mention: a blog, a reviewer, a trade site.",
  no: "A mention cannot be asked for: government, encyclopedias, large publishers and brands.",
  rival: "It sells what you sell, even if it also writes guides. Not a place to ask; you can add it as a competitor.",
};

export const reachText = (reach: Reach | null | undefined) => (reach ? REACH_LABEL[reach] : NOT_SORTED);

export const KIND_TAG: Record<GoalKind, string> = { own: "Your page", other: "Another site", new: "New page" };

export function useGoals(worldId: string | null) {
  return useQuery({
    queryKey: ["goals", worldId],
    enabled: Boolean(worldId),
    queryFn: () => api<{ goals: Goal[] }>(`/api/v1/worlds/${worldId}/goals`),
    select: (data) => data.goals,
  });
}

/** Asked for only once a form is open, so that a page showing a change does not fetch it. */
export function useSuggestions(projectId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["change-suggestions", projectId],
    enabled: enabled && Boolean(projectId),
    staleTime: 60_000,
    queryFn: () => api<Suggestions>(`/api/v1/projects/${projectId}/change-suggestions`),
  });
}

export const isAddress = (value: string) => /^https?:\/\/[^\s/.]+\.[^\s/]+/i.test(value.trim());

const many = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;

/** What a goal does, in one sentence, for its row in the list. */
export function goalText(goal: Goal): string {
  const scope = [
    goal.question_ids.length ? many(goal.question_ids.length, "question") : "",
    goal.topics.length ? `searches about ${goal.topics.map((topic) => `“${topic}”`).join(", ")}` : "",
  ].filter(Boolean).join(" and ");
  const parts: string[] = [];
  if (goal.kind === "new") parts.push("a page with your text");
  if (goal.in_results) {
    parts.push(goal.both_sides
      ? `in the results for ${scope} on both sides, as it reads today`
      : `put in the results for ${scope}`);
  }
  if (goal.kind !== "new" && goal.listing && (goal.both_sides || !goal.in_results)) {
    parts.push(goal.in_results ? "reworded on the changed side" : "its search listing reworded");
  }
  if (goal.page_prompt) parts.push("its text changed when an engine opens it");
  const text = parts.join(", ");
  return text ? `${text[0].toUpperCase()}${text.slice(1)}.` : "";
}

/** The figure an experiment on these goals is judged on: being named when no page of yours is touched. */
export function judgedOn(goals: Goal[] | undefined): "visibility_share" | "mention_rate" {
  return goals?.length && goals.every((goal) => goal.kind === "other") ? "mention_rate" : "visibility_share";
}

export const JUDGED_ON_TEXT: Record<string, string> = {
  visibility_share: "how much of the answer rests on your pages",
  mention_rate: "how often the answer names you",
  citation_rate: "how often the answer cites you",
};
