import type { Components } from "react-markdown";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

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
  return (
    <div className="answer">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {linkCitations(displayAnswer(text, streaming), sources)}
      </ReactMarkdown>
    </div>
  );
}
