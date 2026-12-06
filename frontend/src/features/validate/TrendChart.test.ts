import { describe, expect, it } from "vitest";
import { fillDays } from "@/components/RateChart";
import { axisTop, levelBefore } from "@/features/validate/TrendChart";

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
    const filled = fillDays(
      [day("2026-03-01", 0.1), day("2026-03-02", 0.2), day("2026-03-04", 0.3), day("2026-03-06", 0.3), day("2026-03-07", 0.4)]
        .map((point) => ({ date: point.date, runs: point.runs, values: { value: point.value } })),
    );
    expect(filled.map((row) => `${row.date.slice(8)}:${row.runs ? row.values.value : "gap"}`)).toEqual(
      ["01:0.1", "02:0.2", "03:gap", "04:0.3", "05:gap", "06:0.3", "07:0.4"],
    );
  });

  it("counts calendar days across the end of a month and a year, in any order", () => {
    const filled = fillDays([
      { date: "2027-01-02", runs: 2, values: { value: 1 } },
      { date: "2026-12-30T00:00:00Z", runs: 1, values: { value: 0 } },
    ]);
    expect(filled.map((row) => row.date)).toEqual(["2026-12-30", "2026-12-31", "2027-01-01", "2027-01-02"]);
    expect(filled.map((row) => row.runs)).toEqual([1, 0, 0, 2]);
  });
});
