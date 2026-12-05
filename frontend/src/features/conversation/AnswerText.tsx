import type { Components } from "react-markdown";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

const components: Components = {
  a: ({ href, children }) => {
    const safe = typeof href === "string" && /^(https?:|mailto:)/i.test(href);
    if (!safe) return <span>{children}</span>;
    const external = /^https?:/i.test(href);
    return (
      <a href={href} {...(external ? { target: "_blank", rel: "noopener noreferrer" } : {})}>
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

export function AnswerText({ text, streaming = false }: { text: string; streaming?: boolean }) {
  return (
    <div className="answer">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {displayAnswer(text, streaming)}
      </ReactMarkdown>
    </div>
  );
}
