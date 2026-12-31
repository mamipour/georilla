import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { goalText, KIND_TAG, useGoals } from "@/features/changes/goals";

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
      kind: "Search result",
      key: JSON.stringify(["i", r.topic, r.url, r.title, r.snippet, r.position]),
      label: `${r.url} at position ${r.position || "last"} for “${r.topic}”`,
    })),
    ...(b.overrides ?? []).map((r) => ({
      kind: "Search listing",
      key: JSON.stringify(["o", r.url, r.title, r.snippet]),
      label: r.url,
    })),
    ...(c.page_patches ?? []).map((r) => ({
      kind: "Page rewrite",
      key: JSON.stringify(["p", r.url, r.prompt]),
      label: `${r.url}: ${r.prompt}`,
    })),
    ...(d.mock_pages ?? []).map((r) => ({
      kind: "New page",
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

/** What the change does: the rules the treatment side has and the baseline side does not.
 *
 *  Against the web as it is, which has no rules, that is the change itself, and it is shown the
 *  way the change's own page shows it: one line per page. */
export function WorldDiff({ baselineId, treatmentId }: { baselineId: string; treatmentId: string }) {
  const same = baselineId === treatmentId;
  const baseline = useQuery({ queryKey: ["world-rules", baselineId], queryFn: () => worldRules(baselineId), enabled: Boolean(baselineId) });
  const treatment = useQuery({ queryKey: ["world-rules", treatmentId], queryFn: () => worldRules(treatmentId), enabled: Boolean(treatmentId) });
  const goals = useGoals(same ? null : treatmentId || null);

  if (!baselineId || !treatmentId) return null;
  if (same) {
    return <p className="notice text-sm">Nothing is changed: both sides are the web as it is, so this experiment measures run-to-run noise only.</p>;
  }
  if (!baseline.data || !treatment.data || goals.isPending) return <p className="muted text-sm">Reading the change…</p>;

  const { added, removed } = diffRules(baseline.data, treatment.data);
  const changes = added.length + removed.length;
  if (changes === 0) {
    return (
      <p className="notice text-sm">
        Nothing is changed yet. Add the change you want to test before you start.
      </p>
    );
  }
  if (baseline.data.length === 0 && goals.data?.length) {
    return (
      <section aria-label="What the change does" className="grid gap-2 rounded-lg border p-3 text-sm">
        <h3 className="font-medium">What the change does</h3>
        <ul className="grid gap-1.5">
          {goals.data.map((goal) => (
            <li key={goal.url} className="min-w-0 break-words">
              <span className="rule-added">{KIND_TAG[goal.kind]}</span> {goal.url}
              <span className="muted block">{goalText(goal)}</span>
            </li>
          ))}
        </ul>
        {goals.data.length > 1 ? (
          <p className="muted text-xs">
            More than one page is changed, so the result will not tell you which one caused the effect.
          </p>
        ) : null}
      </section>
    );
  }
  return (
    <section aria-label="What the change does" className="grid gap-2 rounded-lg border p-3 text-sm">
      <h3 className="font-medium">What the change does</h3>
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
