import { describe, expect, it } from "vitest";
import { jobFailure, jobSummary, type DiscoverJob } from "@/features/discover/types";

const job = (fields: Partial<DiscoverJob>): DiscoverJob => ({
  id: "j", kind: "discover_questions", status: "done", error: null, result: {}, created_at: "", updated_at: "", ...fields,
});

describe("jobSummary", () => {
  it("says where the candidates came from and what the calls used", () => {
    const text = jobSummary(job({
      result: {
        candidates_seeded: 4, candidates_generated: 5, candidates_mined: 1, needs_created: 3, duplicates_skipped: 2,
        model_calls: 3, usage: { prompt_tokens: 3000, completion_tokens: 600 }, cost: null,
      },
    }));
    expect(text).toBe(
      "10 candidates proposed (4 from your site, 5 from 3 new needs, 1 from engine searches). 2 duplicates left out. " +
      "3 model calls, 3,600 tokens, no price configured for this model.",
    );
  });

  it("says so when nothing new was found and when the site could not be read", () => {
    expect(jobSummary(job({ result: { duplicates_skipped: 9, site_read: false, model_calls: 1, cost: 0.04, usage: { prompt_tokens: 10 } } })))
      .toBe("No new candidates. 9 duplicates left out. Your website could not be read, so only the description was used. 1 model call, 10 tokens, $0.04.");
    expect(jobSummary(job({ kind: "discover_offerings", result: { offerings_created: 0 } })))
      .toBe("Nothing new to suggest: every offering it found is already listed.");
    expect(jobSummary(job({ kind: "discover_offerings", result: { offerings_created: 1 } }))).toBe("1 offering suggested.");
  });
});

describe("jobFailure", () => {
  it("puts a known cause in words and passes an unknown one through", () => {
    expect(jobFailure(job({ status: "failed", error: "unreadable_response" }))).toBe("the model's reply could not be read");
    expect(jobFailure(job({ status: "failed", error: "odd_thing" }))).toBe("odd_thing");
  });
});
