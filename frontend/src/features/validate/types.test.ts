import { describe, expect, it } from "vitest";
import {
  cellNote,
  cellText,
  coverageText,
  dayText,
  hitRateNote,
  hitRateText,
  predictionText,
  scheduleCost,
  shareUrl,
  tokenFromHash,
  type Prediction,
} from "@/features/validate/types";

describe("outcome wording", () => {
  it("says when a checkpoint comes and what it found", () => {
    expect(cellText({ days: 7, due_on: "2026-12-11", state: "waiting", days_left: 5 })).toBe("Checkpoint in 5 days");
    expect(cellText({ days: 7, due_on: "2026-12-11", state: "waiting", days_left: 1 })).toBe("Checkpoint in 1 day");
    expect(cellText({ days: 7, due_on: "2026-12-11", state: "settling" })).toBe("Waiting for the last answers");
    expect(cellText({ days: 7, due_on: "2026-12-11", state: "graded", grade: "resolved_unattributed" })).toBe("Resolved unattributed");
    expect(cellNote({ days: 7, due_on: "2026-12-11", state: "waiting", days_left: 5 })).toBe("Due 11 Dec 2026");
    expect(cellNote({ days: 7, due_on: "2026-12-11", state: "graded", grade: "verified", direction: "up", difference: 0.382 })).toBe("Live +38.2 pts");
    expect(cellNote({ days: 7, due_on: "2026-12-11", state: "graded", grade: "unchanged", direction: "down", difference: -0.5 })).toBe("Live -50.0 pts, a fall");
    expect(cellNote({ days: 7, due_on: "2026-12-11", state: "graded", grade: "unobservable", reason: "too_few_days" }))
      .toBe("The answers in one window were made on too few days.");
  });

  it("keeps a date on the day the server named", () => {
    expect(dayText("2026-12-01")).toBe("1 Dec 2026");
    expect(dayText(null)).toBe("–");
  });

  it("reports the hit rate as counts, not a percentage of a handful", () => {
    expect(hitRateText({ verified: 1, judged: 2 })).toBe("1 of 2 verified");
    expect(hitRateText({ verified: 0, judged: 0 })).toBe("No 28-day grade yet");
    expect(hitRateNote({ waiting: 2, unobservable: 1 })).toBe("2 waiting for day 28, 1 could not be observed");
  });

  it("puts the simulated prediction beside the live grade only for a metric Simulate supported", () => {
    const prediction: Prediction = {
      visibility_share: { baseline: 0.05, treatment: 0.35, difference: 0.3, low: 0.12, high: 0.48, verdict: "supported" },
      citation_rate: { baseline: 0.2, treatment: 0.3, difference: 0.1, low: -0.1, high: 0.3, verdict: "inconclusive" },
    };
    expect(predictionText(prediction, "visibility_share")).toBe("+30.0 pts (95% interval +12.0 pts to +48.0 pts)");
    expect(predictionText(prediction, "citation_rate")).toBe("Simulate did not find citation rate supported");
  });

  it("warns before a change is recorded on a date with nothing to compare against", () => {
    expect(coverageText({ start: "", end: "", runs: 210, days: 14, questions_short: 0, enough: true }, 14))
      .toBe("210 answers on 14 of the 14 days before: enough to grade against.");
    expect(coverageText({ start: "", end: "", runs: 0, days: 0, questions_short: 5, enough: false }, 14))
      .toBe("No answers in the 14 days before: a change dated here cannot be graded.");
    expect(coverageText({ start: "", end: "", runs: 30, days: 2, questions_short: 0, enough: false }, 14))
      .toBe("30 answers on 2 of the 14 days before: too few days to grade against.");
  });

  it("carries the share token after the # and reads it back", () => {
    const url = shareUrl("https://app.example", "abc-DEF_123");
    expect(url).toBe("https://app.example/shared#abc-DEF_123");
    expect(tokenFromHash(new URL(url).hash)).toBe("abc-DEF_123");
    expect(tokenFromHash("")).toBe("");
  });

  it("says what switching the schedule on spends when the project tracks more questions than these", () => {
    expect(scheduleCost({ runs_per_day: 30, project_runs_per_day: 30, daily_run_cap: 200 })).toBe("");
    expect(scheduleCost({ runs_per_day: 30, project_runs_per_day: 78, daily_run_cap: 200 }))
      .toBe(" The schedule asks every tracked question of the project, which comes to 78 live runs a day; these questions are asked first.");
    expect(scheduleCost({ runs_per_day: 30, project_runs_per_day: 78, daily_run_cap: 50 })).toContain("78 live runs a day, cut to the daily limit of 50;");
  });
});
