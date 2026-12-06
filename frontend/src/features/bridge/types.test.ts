import { describe, expect, it } from "vitest";
import { engineName, evidenceText, ruleText, uncitedText } from "@/features/bridge/types";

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
