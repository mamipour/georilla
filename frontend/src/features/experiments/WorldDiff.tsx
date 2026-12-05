import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";

type Rule = { kind: string; key: string; label: string };

type Listed = {
  injections?: { topic: string; url: string; title: string; snippet: string; position: number }[];
  overrides?: { url: string; title: string; snippet: string }[];
  page_patches?: { url: string; prompt: string }[];
  mock_pages?: { url: string; title: string; content: string }[];
};

/** Every live rule of a world, each with a key that is equal for equal content. */
export async function worldRules(worldId: string): Promise<Rule[]> {
  const [a, b, c, d] = await Promise.all(
    ["injections", "overrides", "page-patches", "mock-pages"].map((path) =>
      api<Listed>(`/api/v1/worlds/${worldId}/${path}`),
    ),
  );
  return [
    ...(a.injections ?? []).map((r) => ({
      kind: "Injected result",
      key: JSON.stringify(["i", r.topic, r.url, r.title, r.snippet, r.position]),
      label: `${r.url} at position ${r.position || "last"} for “${r.topic}”`,
    })),
    ...(b.overrides ?? []).map((r) => ({
      kind: "Listing rewrite",
      key: JSON.stringify(["o", r.url, r.title, r.snippet]),
      label: r.url,
    })),
    ...(c.page_patches ?? []).map((r) => ({
      kind: "Page patch",
      key: JSON.stringify(["p", r.url, r.prompt]),
      label: `${r.url}: ${r.prompt}`,
    })),
    ...(d.mock_pages ?? []).map((r) => ({
      kind: "Mock page",
      key: JSON.stringify(["m", r.url, r.title, r.content]),
      label: r.url,
    })),
  ];
}

export function diffRules(baseline: Rule[], treatment: Rule[]) {
  const inBaseline = new Set(baseline.map((rule) => rule.key));
  const inTreatment = new Set(treatment.map((rule) => rule.key));
  return {
    added: treatment.filter((rule) => !inBaseline.has(rule.key)),
    removed: baseline.filter((rule) => !inTreatment.has(rule.key)),
  };
}

/** What the treatment world changes relative to the baseline. */
export function WorldDiff({ baselineId, treatmentId }: { baselineId: string; treatmentId: string }) {
  const baseline = useQuery({ queryKey: ["world-rules", baselineId], queryFn: () => worldRules(baselineId), enabled: Boolean(baselineId) });
  const treatment = useQuery({ queryKey: ["world-rules", treatmentId], queryFn: () => worldRules(treatmentId), enabled: Boolean(treatmentId) });

  if (!baselineId || !treatmentId) return null;
  if (baselineId === treatmentId) {
    return <p className="notice text-sm">Both sides use the same world, so this experiment measures run-to-run noise only.</p>;
  }
  if (!baseline.data || !treatment.data) return <p className="muted text-sm">Comparing the two worlds…</p>;

  const { added, removed } = diffRules(baseline.data, treatment.data);
  const changes = added.length + removed.length;
  if (changes === 0) {
    return (
      <p className="notice text-sm">
        The treatment world has the same rules as the baseline. Add the change you want to test to the treatment world.
      </p>
    );
  }
  return (
    <section aria-label="What the treatment changes" className="grid gap-2 rounded-lg border p-3 text-sm">
      <h3 className="font-medium">What the treatment changes</h3>
      <ul className="grid gap-1">
        {added.map((rule) => (
          <li key={`a-${rule.key}`} className="min-w-0 break-words">
            <span className="rule-added">Adds</span> {rule.kind.toLowerCase()}: {rule.label}
          </li>
        ))}
        {removed.map((rule) => (
          <li key={`r-${rule.key}`} className="min-w-0 break-words">
            <span className="rule-removed">Removes</span> {rule.kind.toLowerCase()}: {rule.label}
          </li>
        ))}
      </ul>
      {changes > 1 ? (
        <p className="muted text-xs">
          There is more than one difference, so the result will not tell you which one caused the effect.
        </p>
      ) : null}
    </section>
  );
}
