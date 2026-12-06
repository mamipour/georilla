import { describe, expect, it } from "vitest";
import { engineName, evidenceText, rewriteText, ruleText, uncitedText, type Rewrite } from "@/features/bridge/types";

describe("pathway wording", () => {
  it("names the engine and says how many answers the evidence is", () => {
    expect(engineName("claude:anthropic-api")).toBe("Claude");
    expect(engineName("newengine:some-api")).toBe("newengine");
    expect(uncitedText({ target: "claude:anthropic-api", runs: 1, cited_runs: 0 })).toBe("Claude cited you in 0 of 1 answer");
    expect(evidenceText({ questions: 2, runs: 5, targets: ["chatgpt:openai-api", "claude:anthropic-api"] }))
      .toBe("2 questions, 5 answers on ChatGPT and Claude");
    expect(evidenceText({ questions: 1, runs: 15, targets: ["chatgpt:openai-api", "claude:anthropic-api", "perplexity:perplexity-api"] }))
      .toBe("1 question, 15 answers on ChatGPT, Claude and Perplexity");
  });

  it("says where a drafted listing came from and that a new page is only an outline", () => {
    expect(ruleText({ type: "injection", id: "r", url: "https://acme.com/a", topic: "why", title: "A", snippet: "s", listing: "observed" }))
      .toBe('Put https://acme.com/a first in results for "why", listed as "A", the way a live engine was shown it.');
    expect(ruleText({ type: "injection", id: "r", url: "https://acme.com/a", topic: "why", title: "A", snippet: "s", listing: "offering" }))
      .toContain("described from your offering");
    expect(ruleText({ type: "mock_page", id: "m", url: "https://acme.com/answers/x", title: "T", outline: true }))
      .toContain("It is an outline");
  });
});

describe("rewriteText", () => {
  const rewrite = (fields: Partial<Rewrite>): Rewrite => ({ id: "r", status: "done", error: null, world_id: "w", url: "https://acme.com/a", result: null, ...fields });
  const checks = { ok: false, numbers_missing: [], numbers_added: [], links_missing: [], links_added: [], names_added: [] };

  it("says what a rejected rewrite added or lost", () => {
    expect(rewriteText(rewrite({ result: { kept: false, checks: { ...checks, numbers_added: ["30"], names_added: ["Bosch", "Makita"], links_missing: ["https://acme.com/t"] } } })))
      .toBe("The rewrite was not added: it added the number 30; dropped 1 link; added the names Bosch, Makita.");
    expect(rewriteText(rewrite({ result: { kept: true, checks: { ...checks, ok: true } } }))).toContain("kept every number and link");
  });

  it("says why nothing was drafted", () => {
    expect(rewriteText(rewrite({ status: "running" }))).toBe("Drafting the rewrite…");
    expect(rewriteText(rewrite({ status: "failed", error: "page_unreadable" }))).toBe("Not drafted: your page could not be read.");
  });
});
