import { describe, expect, it } from "vitest";
import { diffRules } from "@/features/experiments/WorldDiff";

const rule = (key: string) => ({ kind: "Mock page", key, label: key });

describe("diffRules", () => {
  it("reports what the treatment adds and removes", () => {
    const { added, removed } = diffRules([rule("a"), rule("b")], [rule("b"), rule("c")]);
    expect(added.map((r) => r.key)).toEqual(["c"]);
    expect(removed.map((r) => r.key)).toEqual(["a"]);
  });

  it("finds no difference between a world and its copy", () => {
    expect(diffRules([rule("a")], [rule("a")])).toEqual({ added: [], removed: [] });
  });
});
