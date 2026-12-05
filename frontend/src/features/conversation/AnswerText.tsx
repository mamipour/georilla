import type { Element, ElementContent, Root } from "hast";
import { createContext, useContext, useMemo } from "react";
import type { Components } from "react-markdown";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

/** A name to highlight wherever the answer writes it. */
export type AnswerMark = { name: string; kind: "brand" | "competitor" };

/** Names to highlight in every answer rendered below the provider. Empty by default. */
export const AnswerMarks = createContext<AnswerMark[]>([]);

const MARK_TITLE = { brand: "Your brand", competitor: "A competitor" };

/** Wraps each whole-word occurrence of a marked name in <mark>, leaving code untouched. */
export function markNames(tree: Root, marks: AnswerMark[]) {
  const names = marks.map((mark) => ({ ...mark, name: mark.name.trim() })).filter((mark) => mark.name);
  if (!names.length) return;
  names.sort((first, second) => second.name.length - first.name.length);
  const escaped = names.map((mark) => mark.name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const pattern = new RegExp(`(?<![\\w])(${escaped.join("|")})(?![\\w])`, "gi");
  const kinds = new Map(names.map((mark) => [mark.name.toLowerCase(), mark.kind]));

  const visit = (node: Root | Element) => {
    const out: ElementContent[] = [];
    for (const child of node.children as ElementContent[]) {
      if (child.type === "element") {
        if (!["code", "pre", "mark"].includes(child.tagName)) visit(child);
        out.push(child);
        continue;
      }
      if (child.type !== "text") {
        out.push(child);
        continue;
      }
      let last = 0;
      for (const match of child.value.matchAll(pattern)) {
        const start = match.index ?? 0;
        const kind = kinds.get(match[0].toLowerCase()) ?? "brand";
        if (start > last) out.push({ type: "text", value: child.value.slice(last, start) });
        out.push({
          type: "element",
          tagName: "mark",
          properties: { className: ["mention", `mention-${kind}`], title: MARK_TITLE[kind] },
          children: [{ type: "text", value: match[0] }],
        });
        last = start + match[0].length;
      }
      if (last === 0) out.push(child);
      else if (last < child.value.length) out.push({ type: "text", value: child.value.slice(last) });
    }
    node.children = out as typeof node.children;
  };
  visit(tree);
}

export type AnswerSource = { id: number; url: string; title?: string };

const components: Components = {
  a: ({ href, children }) => {
    const safe = typeof href === "string" && /^(https?:|mailto:)/i.test(href);
    if (!safe) return <span>{children}</span>;
    const external = /^https?:/i.test(href);
    const label = typeof children === "string" ? children : Array.isArray(children) ? children.join("") : "";
    const citation = /^\d+$/.test(String(label));
    return (
      <a
        href={href}
        className={citation ? "cite-chip" : undefined}
        title={citation ? href : undefined}
        {...(external ? { target: "_blank", rel: "noopener noreferrer" } : {})}
      >
        {children}
      </a>
    );
  },
  table: ({ children }) => (
    <div className="answer-table">
      <table>{children}</table>
    </div>
  ),
};

export function displayAnswer(text: string, streaming: boolean) {
  if (!streaming) return text;
  let fences = 0;
  for (const line of text.split("\n")) {
    if (line.startsWith("```")) fences += 1;
  }
  return fences % 2 === 1 ? `${text}\n\`\`\`` : text;
}

/** Turn every [n] marker that names a known source into a link to it. */
export function linkCitations(text: string, sources: AnswerSource[] | undefined) {
  if (!sources?.length) return text;
  const urls = new Map(sources.map((source) => [source.id, source.url]));
  return text.replace(/\[(\d+(?:\s*,\s*\d+)*)\](?!\()/g, (whole, list: string) => {
    const parts = list.split(",").map((part) => Number(part.trim()));
    if (!parts.every((n) => urls.has(n))) return whole;
    return parts.map((n) => `[${n}](${encodeURI(urls.get(n) ?? "")})`).join("");
  });
}

export function AnswerText({
  text,
  streaming = false,
  sources,
}: {
  text: string;
  streaming?: boolean;
  sources?: AnswerSource[];
}) {
  const marks = useContext(AnswerMarks);
  const rehypePlugins = useMemo(() => [() => (tree: Root) => markNames(tree, marks)], [marks]);
  return (
    <div className="answer">
      <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={rehypePlugins} components={components}>
        {linkCitations(displayAnswer(text, streaming), sources)}
      </ReactMarkdown>
    </div>
  );
}
