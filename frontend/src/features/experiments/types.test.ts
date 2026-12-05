import { describe, expect, it } from "vitest";
import { percent, signedPoints, verdictLabel, verdictTone } from "@/features/experiments/types";

describe("experiment wording", () => {
  it("words a verdict as an action", () => {
    expect(verdictLabel("supported")).toBe("Supported: ship it");
    expect(verdictLabel("inconclusive")).toBe("Inconclusive: run more");
    expect(verdictLabel("not_supported")).toBe("Not supported: drop it");
    expect(verdictLabel("no_verdict", "too_few_questions")).toMatch(/fewer than five/);
    expect(verdictLabel("no_verdict", "missing_runs")).toMatch(/did not complete/);
    expect(verdictLabel(null)).toBe("No verdict yet");
  });

  it("colours only a verdict that cleared zero", () => {
    expect(verdictTone("supported")).toBe("verdict-good");
    expect(verdictTone("not_supported")).toBe("verdict-bad");
    expect(verdictTone("no_verdict")).toBe("verdict-flat");
  });

  it("formats shares and differences", () => {
    expect(percent(0.256, 1)).toBe("25.6%");
    expect(percent(null)).toBe("–");
    expect(signedPoints(0.123)).toBe("+12.3 pts");
    expect(signedPoints(-0.05)).toBe("-5.0 pts");
    expect(signedPoints(0)).toBe("0.0 pts");
  });
});
