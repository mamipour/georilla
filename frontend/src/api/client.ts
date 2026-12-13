export class ApiError extends Error {
  status: number;
  code: string;
  fieldErrors?: Record<string, string>;

  constructor(status: number, message: string, code = "", fieldErrors?: Record<string, string>) {
    super(message);
    this.status = status;
    this.code = code;
    this.fieldErrors = fieldErrors;
  }
}

/** What to tell a person for each error code the API sends. */
const MESSAGES: Record<string, string> = {
  not_authenticated: "Your session has ended. Sign in again.",
  server_error: "The server failed to answer. Try again.",
  question_not_accepted: "This question is still a candidate. Accept it in Discover first.",
  discover_job_running: "Discover is already working on this project. Wait for it to finish.",
  model_not_configured: "No model API key is set on the server.",
  nothing_to_read: "The project needs a website or a description to read.",
  offering_name_required: "Give the offering a name.",
  pathway_not_current: "The latest observations no longer support this pathway.",
  page_required: "No page of yours is known for this pathway, so only a new page can be tested.",
  need_text_required: "Say what the need is.",
  offering_not_in_project: "Choose one of this project's offerings.",
  need_not_in_project: "That need no longer exists.",
  pathway_not_in_project: "That pathway no longer exists.",
  rewrite_running: "A rewrite is already being drafted for this pathway.",
  world_not_from_pathway: "Choose a change that was drafted from this pathway.",
  invalid_credentials: "Wrong username or password.",
  too_many_attempts: "Too many failed sign-ins. Wait 15 minutes and try again.",
  csrf_failed: "Your session is out of date. Reload the page and try again.",
  forbidden: "You do not have access to this.",
  not_found: "This no longer exists.",
  conflict: "That already exists.",
  run_active: "An answer is still being written. Wait for it or stop it first.",
  experiment_conversation: "This answer belongs to an experiment and cannot be continued. Ask in Explore instead.",
  already_terminal: "This run has already finished.",
  last_world: "This is the only one left, so it cannot be archived.",
  default_world: "The web as it is cannot be archived.",
  world_not_in_project: "That change belongs to another project.",
  model_not_allowed: "That model is not available on this server.",
  effort_not_allowed: "That effort level is not available on this server.",
  mode_not_allowed: "That run mode is not available on this server.",
  message_required: "Write a question first.",
  question_required: "Write a question first.",
  question_text_required: "Write the question first.",
  question_text_too_long: "The question is too long (2,000 characters at most).",
  question_exists: "That question is already in the list.",
  questions_required: "Choose at least one question.",
  question_not_in_project: "One of the questions belongs to another project.",
  experiment_name_required: "Give the experiment a name.",
  experiment_not_draft: "This experiment has already started and can no longer be changed.",
  experiment_not_running: "This experiment is not running.",
  n_out_of_range: "Runs per side must be between 1 and 20.",
  too_many_runs: "That is too many runs for one experiment. Use fewer questions or fewer runs.",
  engine_target_unknown: "That engine is not one GeoRilla can observe.",
  engine_target_not_configured: "That engine has no API key on the server yet.",
  engine_target_needs_native_mode: "An engine can only be chosen for a live run.",
  no_engine_target_configured: "No AI engine has an API key on the server yet, so nothing can be observed.",
  daily_run_cap_reached: "That would pass this project's daily limit of observation runs. Raise the limit in Settings or ask for fewer runs.",
  k_out_of_range: "Runs per question must be between 1 and 20.",
  daily_run_cap_out_of_range: "The daily limit must be between 0 and 5,000.",
  competitor_name_required: "Give the competitor a name.",
  model_provider_not_configured: "Add OPENAI_API_KEY on the server before starting an experiment.",
  sentence_transformers_not_installed: "The embedding model is not installed on the server.",
  experiment_not_supported: "Only an experiment Simulate found supported is followed on the real engines.",
  url_invalid: "Give the full address of the page, starting with https://.",
  date_in_future: "The day the change went live cannot be in the future.",
  date_too_old: "The day the change went live cannot be more than a year ago.",
  shipped_change_unchanged: "That is the change already on record.",
  no_shipped_change: "There is no shipped change on record to withdraw.",
  share_kind_unknown: "That cannot be shared.",
  share_days_out_of_range: "A link can last between 1 and 365 days.",
  experiment_required: "Choose the experiment to share.",
  experiment_not_in_project: "That experiment belongs to another project.",
  experiment_not_finished: "An experiment can be shared once it has finished.",
  link_not_found: "This link is not available.",
  link_expired: "This link has expired.",
};

type ValidationItem = { loc?: (string | number)[]; msg?: string };

function describe(status: number, data: unknown): { message: string; code: string; fields?: Record<string, string> } {
  const detail = (data as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") {
    const code = detail.replace(/ /g, "_");
    return { code, message: MESSAGES[code] ?? detail };
  }
  if (Array.isArray(detail)) {
    const fields: Record<string, string> = {};
    for (const item of detail as ValidationItem[]) {
      const name = String(item.loc?.[item.loc.length - 1] ?? "request");
      fields[name] = item.msg ?? "Invalid value";
    }
    const first = Object.entries(fields)[0];
    return { code: "validation", message: first ? `${first[0]}: ${first[1]}` : "Some fields are invalid.", fields };
  }
  if (status >= 500) return { code: "server_error", message: "The server failed to answer. Try again." };
  return { code: "request_failed", message: `Request failed (${status}).` };
}

let csrfToken = "";

export function setCsrf(token: string) {
  csrfToken = token;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body) headers.set("content-type", "application/json");
  const method = (init.method ?? "GET").toUpperCase();
  if (csrfToken && method !== "GET" && method !== "HEAD") headers.set("X-CSRF-Token", csrfToken);
  const response = await fetch(path, { ...init, headers, credentials: "include" });
  const text = await response.text();
  let data: unknown = {};
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      // A proxy or crash page answered with something that is not JSON.
      data = {};
    }
  }
  if (!response.ok) {
    if (
      response.status === 401 &&
      !path.endsWith("/auth/login") &&
      typeof window !== "undefined" &&
      !window.location.pathname.startsWith("/login")
    ) {
      window.location.assign("/login");
    }
    const { message, code, fields } = describe(response.status, data);
    throw new ApiError(response.status, message, code, fields);
  }
  return data as T;
}
