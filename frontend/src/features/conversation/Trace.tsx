import { overrideForStep, traceCounts, type OverrideRow, type TraceStep } from "@/features/conversation/stream";

const KIND_CLASS: Record<TraceStep["kind"], string> = {
  search: "step-search",
  open: "step-open",
  read: "step-page",
  find: "step-find",
};

const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

export function Trace({
  steps,
  overrides,
  selectedSeq,
  onSelect,
}: {
  steps: TraceStep[];
  overrides?: OverrideRow[];
  selectedSeq: number | null;
  onSelect: (seq: number) => void;
}) {
  const counts = traceCounts(steps);
  const unmatched = steps.filter((step) => overrideChip(step, overrides) === "no rule matched").length;
  const summary = [
    count(counts.searches, "search", "searches"),
    count(counts.opens, "page opened", "pages opened"),
    counts.finds ? count(counts.finds, "find", "finds") : "",
    counts.reads ? count(counts.reads, "read", "reads") : "",
    counts.modified ? `${counts.modified} modified` : "",
    unmatched ? `${unmatched} unmatched` : "",
  ].filter(Boolean).join(" · ");
  return (
    <details className="rounded-lg border px-3 py-2 text-sm">
      <summary>{summary || "No research steps"}</summary>
      <TraceList steps={steps} overrides={overrides} selectedSeq={selectedSeq} onSelect={onSelect} />
    </details>
  );
}

export function TraceList({
  steps,
  overrides,
  selectedSeq,
  onSelect,
}: {
  steps: TraceStep[];
  overrides?: OverrideRow[];
  selectedSeq: number | null;
  onSelect: (seq: number) => void;
}) {
  if (!steps.length) return <p className="muted mt-2">No tool steps were disclosed.</p>;
  return (
    <ol className="mt-2 grid gap-2">
      {steps.map((step) => {
        const chip = overrideChip(step, overrides);
        return (
          <li key={step.seq}>
            <button
              type="button"
              className={`${KIND_CLASS[step.kind]} flex w-full items-start gap-2 px-2 py-2 text-left ${selectedSeq === step.seq ? "ring-2 ring-[var(--primary)]" : ""} ${step.status === "failed" || step.status === "fixture_miss" ? "step-failed" : ""}`}
              onClick={() => onSelect(step.seq)}
              aria-pressed={selectedSeq === step.seq}
            >
              <span className="step-mark">{String(step.seq).padStart(2, "0")}</span>
              <span className="step-label min-w-0 flex-1">
                <span className="flex flex-wrap items-center gap-2">
                  <span>{stepTitle(step)}</span>
                  {step.modified ? <span className="step-chip">modified</span> : null}
                  {chip === "no rule matched" ? <span className="step-chip step-chip-miss">{chip}</span> : null}
                  {chip === "rule applied" ? <span className="step-chip step-chip-hit">{chip}</span> : null}
                </span>
              </span>
            </button>
          </li>
        );
      })}
    </ol>
  );
}

/** Which audit chip a search step earns. Steps without configured rules earn none. */
export function overrideChip(step: TraceStep, overrides: OverrideRow[] | undefined): "rule applied" | "no rule matched" | null {
  const row = overrideForStep(step, overrides);
  if (!row || !row.configured.length) return null;
  return row.matched ? "rule applied" : "no rule matched";
}

function stepTitle(step: TraceStep) {
  if (step.kind === "search") return step.query ? `Search: ${step.query}` : "Search";
  if (step.kind === "find") return step.pattern ? `Find “${step.pattern}”` : "Find in page";
  if (step.kind === "read") return step.url ? `Read ${step.url}` : "Read page";
  return step.url ? `Open ${step.url}` : "Open page";
}
