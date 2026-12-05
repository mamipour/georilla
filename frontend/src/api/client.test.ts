import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "@/api/client";

function respond(status: number, body: string) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(body, { status })));
}

async function failure(path = "/api/v1/x"): Promise<ApiError> {
  try {
    await api(path);
  } catch (error) {
    return error as ApiError;
  }
  throw new Error("expected the request to fail");
}

afterEach(() => vi.unstubAllGlobals());

describe("api errors", () => {
  it("turns a known error code into a sentence", async () => {
    respond(409, JSON.stringify({ detail: "run_active" }));
    const error = await failure();
    expect(error.code).toBe("run_active");
    expect(error.message).toMatch(/still being written/);
  });

  it("shows an unknown code as the server sent it", async () => {
    respond(422, JSON.stringify({ detail: "password must be at least 12 characters" }));
    expect((await failure()).message).toBe("password must be at least 12 characters");
  });

  it("names the field in a validation error", async () => {
    respond(422, JSON.stringify({ detail: [{ loc: ["body", "website_url"], msg: "Field required" }] }));
    const error = await failure();
    expect(error.message).toBe("website_url: Field required");
    expect(error.fieldErrors).toEqual({ website_url: "Field required" });
  });

  it("survives an error body that is not JSON", async () => {
    respond(502, "<html>Bad gateway</html>");
    const error = await failure();
    expect(error).toBeInstanceOf(ApiError);
    expect(error.message).toMatch(/server failed/);
  });

  it("returns parsed JSON on success", async () => {
    respond(200, JSON.stringify({ ok: true }));
    await expect(api("/api/v1/x")).resolves.toEqual({ ok: true });
  });
});
