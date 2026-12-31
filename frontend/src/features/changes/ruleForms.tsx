import { Check, X } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/Button";

/** The four kinds of rule a change is made of, and the form for each. The forms open in a dialog
 *  that may sit above another form (the experiment setup), and React passes a submit up through a
 *  portal, so each one stops its own submit from reaching the page's form. */

export type Injection = {
  id: string;
  topic: string;
  url: string;
  title: string;
  snippet: string;
  position: number;
  /** The question whose runs it applies to; none means any search about the topic. */
  question_id?: string | null;
  /** In the results today too, so an experiment shows it on both sides. */
  on_both_sides?: boolean;
  created_at: string;
};

export type Override = {
  id: string;
  url: string;
  title: string;
  snippet: string;
  created_at: string;
};

export type PagePatch = {
  id: string;
  url: string;
  prompt: string;
  created_at: string;
};

export type MockPage = {
  id: string;
  url: string;
  title: string;
  content: string;
  created_at: string;
};

export type CacheEntry = {
  id: string;
  query: string;
  results: { url: string; title: string; snippet: string }[];
  source: string;
  created_at: string;
};

export function FieldRow({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <label className="grid gap-1 text-[13px] font-medium">
      {label}
      {children}
    </label>
  );
}

export const INPUT = "mt-0.5 h-9 w-full rounded-lg border bg-[var(--surface)] px-3 text-sm";
export const TEXTAREA = "mt-0.5 w-full rounded-lg border bg-[var(--surface)] px-3 py-2 text-sm min-h-24";

export function InjectionForm({
  initial,
  pending,
  onSave,
  onCancel,
}: {
  initial?: Injection;
  pending: boolean;
  onSave: (body: { topic: string; url: string; title: string; snippet: string; position: number }) => void;
  onCancel: () => void;
}) {
  const [topic, setTopic] = useState(initial?.topic ?? "");
  const [url, setUrl] = useState(initial?.url ?? "");
  const [title, setTitle] = useState(initial?.title ?? "");
  const [snippet, setSnippet] = useState(initial?.snippet ?? "");
  const [position, setPosition] = useState(initial?.position ?? 1);

  return (
    <form
      className="grid gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        e.stopPropagation();
        onSave({ topic, url, title, snippet, position });
      }}
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <FieldRow label="Topic (the kind of search this applies to)">
          <input
            className={INPUT}
            required
            value={topic}
            onChange={(e) => setTopic(e.target.value)}
            placeholder="best CRM for small teams"
          />
        </FieldRow>
        <FieldRow label="URL">
          <input
            className={INPUT}
            required
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://example.com/page"
          />
        </FieldRow>
        <FieldRow label="Title">
          <input className={INPUT} value={title} onChange={(e) => setTitle(e.target.value)} />
        </FieldRow>
        <FieldRow label="Position (0 adds it last)">
          <input
            type="number"
            min={0}
            className={INPUT}
            value={position}
            onChange={(e) => setPosition(Number(e.target.value))}
          />
        </FieldRow>
      </div>
      <FieldRow label="Snippet">
        <textarea
          className={TEXTAREA}
          value={snippet}
          onChange={(e) => setSnippet(e.target.value)}
          style={{ minHeight: "4rem" }}
        />
      </FieldRow>
      <FormActions pending={pending} onCancel={onCancel} />
    </form>
  );
}

export function OverrideForm({
  initial,
  pending,
  onSave,
  onCancel,
}: {
  initial?: Override;
  pending: boolean;
  onSave: (body: { url: string; title: string; snippet: string }) => void;
  onCancel: () => void;
}) {
  const [url, setUrl] = useState(initial?.url ?? "");
  const [title, setTitle] = useState(initial?.title ?? "");
  const [snippet, setSnippet] = useState(initial?.snippet ?? "");

  return (
    <form
      className="grid gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        e.stopPropagation();
        onSave({ url, title, snippet });
      }}
    >
      <FieldRow label="URL">
        <input
          className={INPUT}
          required={!initial}
          disabled={Boolean(initial)}
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="https://example.com/page"
        />
      </FieldRow>
      <FieldRow label="Title">
        <input className={INPUT} value={title} onChange={(e) => setTitle(e.target.value)} />
      </FieldRow>
      <FieldRow label="Snippet">
        <textarea
          className={TEXTAREA}
          value={snippet}
          onChange={(e) => setSnippet(e.target.value)}
          style={{ minHeight: "4rem" }}
        />
      </FieldRow>
      <FormActions pending={pending} onCancel={onCancel} />
    </form>
  );
}

export function PagePatchForm({
  initial,
  pending,
  onSave,
  onCancel,
}: {
  initial?: PagePatch;
  pending: boolean;
  onSave: (body: { url: string; prompt: string }) => void;
  onCancel: () => void;
}) {
  const [url, setUrl] = useState(initial?.url ?? "");
  const [prompt, setPrompt] = useState(initial?.prompt ?? "");

  return (
    <form
      className="grid gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        e.stopPropagation();
        onSave({ url, prompt });
      }}
    >
      <FieldRow label="URL">
        <input
          className={INPUT}
          required={!initial}
          disabled={Boolean(initial)}
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="https://example.com/page"
        />
      </FieldRow>
      <FieldRow label="What to change on the page">
        <textarea
          className={TEXTAREA}
          required
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          placeholder="Remove all pricing information from this page."
        />
      </FieldRow>
      <FormActions pending={pending} onCancel={onCancel} />
    </form>
  );
}

export function MockPageForm({
  initial,
  pending,
  onSave,
  onCancel,
}: {
  initial?: MockPage;
  pending: boolean;
  onSave: (body: { url: string; title: string; content: string }) => void;
  onCancel: () => void;
}) {
  const [url, setUrl] = useState(initial?.url ?? "");
  const [title, setTitle] = useState(initial?.title ?? "");
  const [content, setContent] = useState(initial?.content ?? "");

  return (
    <form
      className="grid gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        e.stopPropagation();
        onSave({ url, title, content });
      }}
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <FieldRow label="URL">
          <input
            className={INPUT}
            required={!initial}
            disabled={Boolean(initial)}
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://example.com/page"
          />
        </FieldRow>
        <FieldRow label="Title">
          <input
            className={INPUT}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
        </FieldRow>
      </div>
      <FieldRow label="Page content (markdown)">
        <textarea
          className={TEXTAREA}
          required
          value={content}
          onChange={(e) => setContent(e.target.value)}
          style={{ minHeight: "8rem" }}
          placeholder="# Example page&#10;&#10;This is controlled content the model will read."
        />
      </FieldRow>
      <FormActions pending={pending} onCancel={onCancel} />
    </form>
  );
}

export function FormActions({
  pending,
  onCancel,
  saveLabel = "Save",
}: {
  pending: boolean;
  onCancel: () => void;
  saveLabel?: string;
}) {
  return (
    <div className="flex justify-end gap-2">
      <Button type="button" variant="outline" onClick={onCancel}><X aria-hidden />
        Cancel
      </Button>
      <Button type="submit" variant="default" disabled={pending}><Check aria-hidden />
        {saveLabel}
      </Button>
    </div>
  );
}
