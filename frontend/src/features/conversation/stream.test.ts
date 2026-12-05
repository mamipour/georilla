import { describe, expect, it } from "vitest";
import { linkCitations } from "@/features/conversation/AnswerText";
import { reduceRun, type SseEvent } from "@/features/conversation/stream";

let id = 0;
const event = (type: string, data: Record<string, unknown>): SseEvent => ({ id: ++id, type, data: { data } });

describe("reduceRun", () => {
  it("builds search and page steps and reads the final sources", () => {
    const view = reduceRun([
      event("run.started", { status: "running" }),
      event("search.started", { call_id: "a", query: "best crm" }),
      event("search.completed", {
        call_id: "a", query: "best crm", modified: true,
        results: [{ id: 1, url: "https://acme.com", title: "Acme", snippet: "", origin: "sources", position: 1 }],
        original: [{ url: "https://rival.com", title: "Rival", snippet: "", position: 1 }],
      }),
      event("page.started", { call_id: "b", url: "https://acme.com" }),
      event("page.started", { call_id: "c", url: "https://rival.com" }),
      event("page.completed", { call_id: "b", url: "https://acme.com", kind: "open", text: "Acme page" }),
      event("tool.failed", { call_id: "c", error: { error: "address_not_public" } }),
      event("answer.delta", { text: "Acme is good [1]." }),
      event("run.completed", { status: "completed", text: "Acme is good [1].", sources: [{ id: 1, url: "https://acme.com" }] }),
    ]);
    expect(view.terminal).toBe(true);
    expect(view.status).toBe("completed");
    expect(view.steps.map((step) => [step.kind, step.status])).toEqual([
      ["search", "delivered"], ["open", "delivered"], ["open", "failed"],
    ]);
    expect(view.steps[0].modified).toBe(true);
    expect(view.steps[0].results?.[0].opened_later).toBe(true);
    expect(view.steps[0].original?.[0].url).toBe("https://rival.com");
    expect(view.steps[1].text).toBe("Acme page");
    expect(view.sources).toEqual([{ id: 1, url: "https://acme.com" }]);
  });

  it("reports a run that used every round as incomplete with its own status", () => {
    const view = reduceRun([event("run.incomplete", { status: "round_budget_exhausted", text: "" })]);
    expect(view.terminal).toBe(true);
    expect(view.status).toBe("round_budget_exhausted");
  });
});

describe("linkCitations", () => {
  const sources = [{ id: 1, url: "https://acme.com/a b" }, { id: 2, url: "https://rival.com" }];

  it("links markers that name a known source", () => {
    expect(linkCitations("Good [1]. Both [1, 2].", sources)).toBe(
      "Good [1](https://acme.com/a%20b). Both [1](https://acme.com/a%20b)[2](https://rival.com).",
    );
  });

  it("leaves unknown markers and existing links alone", () => {
    expect(linkCitations("See [9] and [1](https://x.com).", sources)).toBe("See [9] and [1](https://x.com).");
    expect(linkCitations("No sources [1].", [])).toBe("No sources [1].");
  });
});
