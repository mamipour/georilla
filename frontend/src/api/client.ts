export class ApiError extends Error {
  status: number;
  fieldErrors?: Record<string, string>;
  details?: { shorter_branch?: { conversation_id?: string; message_id?: string | null } };

  constructor(
    status: number,
    message: string,
    fieldErrors?: Record<string, string>,
    details?: ApiError["details"],
  ) {
    super(message);
    this.status = status;
    this.fieldErrors = fieldErrors;
    this.details = details;
  }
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
  const data = text
    ? (JSON.parse(text) as {
        error?: {
          message?: string;
          field_errors?: Record<string, string>;
          shorter_branch?: { conversation_id?: string; message_id?: string | null };
        };
      })
    : {};
  if (!response.ok) {
    if (
      response.status === 401 &&
      !path.endsWith("/auth/login") &&
      typeof window !== "undefined" &&
      !window.location.pathname.startsWith("/login")
    ) {
      window.location.assign("/login");
    }
    throw new ApiError(
      response.status,
      data.error?.message ?? "Request failed",
      data.error?.field_errors,
      data.error,
    );
  }
  return data as T;
}
