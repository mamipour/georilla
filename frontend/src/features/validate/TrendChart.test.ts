import { describe, expect, it } from "vitest";
import { axisTop, levelBefore, segments } from "@/features/validate/TrendChart";

const day = (date: string, value: number, runs = 3) => ({ date, value, runs });

describe("the trend chart", () => {
  it("rounds the axis up to a level a reader knows", () => {
    expect(axisTop(0.04)).toBe(0.1);
    expect(axisTop(0.1)).toBe(0.1);
    expect(axisTop(0.22)).toBe(0.25);
    expect(axisTop(0.6)).toBe(1);
    expect(axisTop(1.4)).toBe(1);
  });

  it("averages the days before the reference date by how many answers each holds", () => {
    const points = [day("2026-03-01", 0, 9), day("2026-03-02", 1, 3), day("2026-03-03", 1, 30)];
    expect(levelBefore(points, "2026-03-03")).toBeCloseTo(0.25);
    expect(levelBefore(points, "2026-03-01")).toBeNull();
  });

  it("breaks the line where a day has no answers instead of drawing through it", () => {
    const runs = segments([day("2026-03-01", 0.1), day("2026-03-02", 0.2), day("2026-03-04", 0.3), day("2026-03-06", 0.3), day("2026-03-07", 0.4)]);
    expect(runs.map((run) => run.map((point) => point.date.slice(8)))).toEqual([["01", "02"], ["04"], ["06", "07"]]);
  });
});
