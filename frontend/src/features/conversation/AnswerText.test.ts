import type { Element, Root } from "hast";
import { describe, expect, it } from "vitest";
import { markNames } from "@/features/conversation/AnswerText";

const text = (value: string) => ({ type: "text" as const, value });
const element = (tagName: string, children: Element["children"]): Element => ({ type: "element", tagName, properties: {}, children });

describe("markNames", () => {
  it("wraps whole-word names, longest first, and reports whose they are", () => {
    const tree: Root = { type: "root", children: [element("p", [text("Try Acme CRM or acme, not Acmeology. Rival Co is close.")])] };
    markNames(tree, [
      { name: "Acme", kind: "brand" },
      { name: "Acme CRM", kind: "brand" },
      { name: "Rival Co", kind: "competitor" },
    ]);
    const paragraph = tree.children[0] as Element;
    const marks = paragraph.children.filter((child): child is Element => child.type === "element");
    expect(marks.map((mark) => (mark.children[0] as { value: string }).value)).toEqual(["Acme CRM", "acme", "Rival Co"]);
    expect(marks.map((mark) => mark.properties.className)).toEqual([
      ["mention", "mention-brand"],
      ["mention", "mention-brand"],
      ["mention", "mention-competitor"],
    ]);
    const plain = paragraph.children.filter((child) => child.type === "text").map((child) => (child as { value: string }).value);
    expect(plain.join("|")).toBe("Try | or |, not Acmeology. | is close.");
  });

  it("leaves code alone, reaches into nested elements, and escapes names", () => {
    const tree: Root = {
      type: "root",
      children: [
        element("p", [element("strong", [text("C++ Co")]), text(" beats "), element("code", [text("C++ Co")])]),
        element("pre", [element("code", [text("C++ Co")])]),
      ],
    };
    markNames(tree, [{ name: "C++ Co", kind: "competitor" }]);
    const [paragraph, pre] = tree.children as Element[];
    expect(((paragraph.children[0] as Element).children[0] as Element).tagName).toBe("mark");
    expect(((paragraph.children[2] as Element).children[0] as { type: string }).type).toBe("text");
    expect(((pre.children[0] as Element).children[0] as { type: string }).type).toBe("text");
  });

  it("does nothing without names", () => {
    const tree: Root = { type: "root", children: [element("p", [text("Acme")])] };
    markNames(tree, [{ name: "  ", kind: "brand" }]);
    expect(((tree.children[0] as Element).children[0] as { type: string }).type).toBe("text");
  });
});
