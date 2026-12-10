import type { Question } from "@/features/experiments/types";

export type Offering = {
  id: string;
  name: string;
  summary: string;
  terms: string[];
  page_urls: string[];
  origin: "manual" | "suggested";
};

export type JobKind = "discover_offerings" | "discover_questions";

export type DiscoverJob = {
  id: string;
  kind: JobKind;
  status: "queued" | "running" | "done" | "failed";
  error: string | null;
  result: {
    model?: string;
    model_calls?: number;
    site_read?: boolean;
    site_error?: string | null;
    offerings_created?: number;
    offerings_known?: number;
    offerings_skipped?: string[];
    candidates_seeded?: number;
    candidates_generated?: number;
    candidates_mined?: number;
    duplicates_skipped?: number;
    needs_created?: number;
    usage?: { prompt_tokens?: number; completion_tokens?: number } | null;
    cost?: number | null;
  } | null;
  created_at: string;
  updated_at: string;
};

export type DiscoverOverview = {
  offerings: number;
  needs: number;
  has_offering_terms: boolean;
  has_site_or_description: boolean;
  candidates: number;
  rejected: number;
  accepted: number;
  candidates_by_origin: Record<string, number>;
  unmined_searches: number;
  model: string;
  model_configured: boolean;
  model_calls: Record<JobKind, number>;
  job: DiscoverJob | null;
};

export type Candidate = Question;

export const ORIGIN_LABEL: Record<string, string> = {
  manual: "Typed",
  seeded: "From your site",
  generated: "From a need",
  mined: "Engine search",
};

export const ORIGIN_HINT: Record<string, string> = {
  seeded: "Written from your home page and description",
  generated: "Written around a customer need behind one of your offerings",
  mined: "The words a real AI engine searched for while answering another question. Not a question a person asked: accept one only to track those words as they are.",
};

export const DIRECTNESS_LABEL: Record<string, string> = {
  direct: "Direct",
  adjacent: "Adjacent",
  indirect: "Indirect",
};

export const DIRECTNESS_HINT: Record<string, string> = {
  direct: "Names your brand",
  adjacent: "Names what you sell, not your brand",
  indirect: "Names neither your brand nor what you sell",
};

const JOB_FAILURE: Record<string, string> = {
  provider_auth: "the model provider rejected the API key",
  provider_rate_limit: "the model provider's rate limit was reached",
  provider_timeout: "the model took too long",
  provider_unreachable: "the model provider could not be reached",
  provider_rejected: "the model provider refused the request",
  unreadable_response: "the model's reply could not be read",
  model_not_configured: "no model API key is set on the server",
  nothing_to_read: "your website could not be read and the project has no description",
  interrupted: "the worker stopped before it finished",
  job_error: "something went wrong on the server",
};

export function jobFailure(job: DiscoverJob): string {
  return JOB_FAILURE[job.error ?? ""] ?? job.error ?? "it did not finish";
}

const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** One sentence on what a finished job did. */
export function jobSummary(job: DiscoverJob): string {
  const r = job.result ?? {};
  const parts: string[] = [];
  if (job.kind === "discover_offerings") {
    parts.push(
      r.offerings_created
        ? `${count(r.offerings_created, "offering")} suggested`
        : "Nothing new to suggest: every offering it found is already listed",
    );
  } else {
    const made = (r.candidates_seeded ?? 0) + (r.candidates_generated ?? 0) + (r.candidates_mined ?? 0);
    parts.push(made ? `${count(made, "candidate")} proposed` : "No new candidates");
    const detail = [
      r.candidates_seeded ? `${r.candidates_seeded} from your site` : "",
      r.candidates_generated ? `${r.candidates_generated} from ${count(r.needs_created ?? 0, "new need")}` : "",
      r.candidates_mined ? `${r.candidates_mined} from engine searches` : "",
    ].filter(Boolean);
    if (detail.length) parts[0] += ` (${detail.join(", ")})`;
    if (r.duplicates_skipped) parts.push(`${count(r.duplicates_skipped, "duplicate")} left out`);
    if (r.offerings_skipped?.length) parts.push(`No needs for ${r.offerings_skipped.join(", ")}: the reply could not be read`);
  }
  if (r.site_read === false) parts.push("Your website could not be read, so only the description was used");
  const tokens = (r.usage?.prompt_tokens ?? 0) + (r.usage?.completion_tokens ?? 0);
  const spend = [
    r.model_calls ? count(r.model_calls, "model call") : "",
    tokens ? `${tokens.toLocaleString()} tokens` : "",
    typeof r.cost === "number" ? `$${r.cost.toFixed(2)}` : tokens ? "no price configured for this model" : "",
  ].filter(Boolean);
  return `${parts.join(". ")}.${spend.length ? ` ${spend.join(", ")}.` : ""}`;
}
