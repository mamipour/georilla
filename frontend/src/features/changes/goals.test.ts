import { describe, expect, it } from "vitest";
import { goalText, isAddress, judgedOn, reachText, type Goal } from "@/features/changes/goals";

const goal = (fields: Partial<Goal>): Goal => ({
  url: "https://giftblog.net/best", host: "giftblog.net", kind: "other", listing: null, today: null,
  in_results: false, both_sides: false, question_ids: [], topics: [], position: 1, page_prompt: "", new_page: null,
  rules: { injections: [], override: null, page_patch: null, mock_page: null },
  ...fields,
});
const LISTING = { title: "Best widgets", snippet: "Acme widgets do not rattle." };

describe("goalText", () => {
  it("says a page shown on both sides is reworded on the changed side only", () => {
    expect(goalText(goal({ in_results: true, both_sides: true, question_ids: ["a", "b"], listing: LISTING }))).toBe(
      "In the results for 2 questions on both sides, as it reads today, reworded on the changed side.",
    );
  });

  it("says a page put in the results is found on the changed side", () => {
    expect(goalText(goal({ kind: "own", in_results: true, question_ids: ["a"], listing: LISTING }))).toBe("Put in the results for 1 question.");
  });

  it("names a rewording alone, and a change to the page's text", () => {
    expect(goalText(goal({ listing: LISTING, page_prompt: "Add a line." }))).toBe(
      "Its search listing reworded, its text changed when an engine opens it.",
    );
  });

  it("names the searches of a result added by hand", () => {
    expect(goalText(goal({ kind: "new", in_results: true, topics: ["best crm"], new_page: { title: "T", content: "C" } }))).toBe(
      "A page with your text, put in the results for searches about “best crm”.",
    );
  });
});

describe("judgedOn", () => {
  it("is being named only when every page changed is someone else's", () => {
    expect(judgedOn([goal({}), goal({ url: "https://forum.example.com/t" })])).toBe("mention_rate");
    expect(judgedOn([goal({}), goal({ kind: "own" })])).toBe("visibility_share");
    expect(judgedOn([])).toBe("visibility_share");
    expect(judgedOn(undefined)).toBe("visibility_share");
  });
});

describe("isAddress", () => {
  it("wants a scheme and a host with a dot", () => {
    expect(isAddress(" https://acme.com/crm ")).toBe(true);
    expect(isAddress("acme.com/crm")).toBe(false);
    expect(isAddress("https://localhost")).toBe(false);
  });
});

describe("reachText", () => {
  it("says a site nothing has sorted is not sorted", () => {
    expect(reachText("ask")).toBe("Can ask");
    expect(reachText(null)).toBe("Not sorted");
  });
});
