import { Check, Pencil, Plus, Trash2, X } from "lucide-react";
import { momentText } from "@/lib/dates";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError } from "@/api/client";
import type { EngineTarget } from "@/features/observe/types";
import { Button } from "@/components/Button";
import { InfoTip } from "@/components/Tooltip";

type Project = {
  id: string;
  engine_targets: string[];
  observe_k: number;
  schedule_enabled: boolean;
  daily_run_cap: number;
  observe_force_search: boolean;
  next_observation_at: string | null;
};
type Competitor = { id: string; name: string; aliases: string[]; domains: string[] };

const INPUT = "mt-1.5 h-10 w-full rounded-lg border bg-[var(--surface)] px-3 text-sm";
const list = (value: string) => value.split(",").map((part) => part.trim()).filter(Boolean);

/** Which real AI engines the project is observed on, how often, and within what limit. */
export function EngineSettings({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const project = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => api<Project>(`/api/v1/projects/${projectId}`),
  });
  const targets = useQuery({
    queryKey: ["engine-targets"],
    queryFn: () => api<{ targets: EngineTarget[] }>("/api/v1/engine-targets"),
  });
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  const [k, setK] = useState(5);
  const [cap, setCap] = useState(200);
  const [schedule, setSchedule] = useState(false);
  const [forceSearch, setForceSearch] = useState(false);
  const [saved, setSaved] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!project.data) return;
    setChosen(new Set(project.data.engine_targets));
    setK(project.data.observe_k);
    setCap(project.data.daily_run_cap);
    setSchedule(project.data.schedule_enabled);
    setForceSearch(project.data.observe_force_search);
  }, [project.data]);

  const save = useMutation({
    mutationFn: () =>
      api(`/api/v1/projects/${projectId}`, {
        method: "PATCH",
        body: JSON.stringify({
          engine_targets: [...chosen], observe_k: k, daily_run_cap: cap, schedule_enabled: schedule,
          observe_force_search: forceSearch,
        }),
      }),
    onSuccess: () => {
      setError("");
      setSaved("Saved.");
      void queryClient.invalidateQueries({ queryKey: ["project", projectId] });
    },
    onError: (err) => {
      setSaved("");
      setError(err instanceof ApiError ? err.message : "Could not save");
    },
  });

  const available = targets.data?.targets ?? [];
  const usable = available.filter((target) => target.configured);
  const forcible = usable.filter((target) => target.can_force_search);
  const unpriced = [...new Set(usable.filter((target) => target.priced === false).map((target) => target.model))];
  const active = chosen.size ? usable.filter((target) => chosen.has(target.key)).length : usable.length;

  function toggle(key: string) {
    setChosen((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  return (
    <form
      className="panel grid gap-4 p-5"
      aria-label="AI engines"
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        save.mutate();
      }}
    >
      <h2 className="flex items-center gap-1.5 text-sm font-medium">
        AI engines
        <InfoTip label="About AI engines">
          <p>The real engines your questions are asked on. An engine needs its API key on the server.</p>
          <p>With none ticked, every engine that has a key is used.</p>
        </InfoTip>
      </h2>
      <ul className="grid gap-2">
        {available.map((target) => (
          <li key={target.key}>
            <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" className="mt-1" disabled={!target.configured} checked={chosen.has(target.key)} onChange={() => toggle(target.key)} />
              <span className="min-w-0">
                <span className="block">{target.label}</span>
                <span className="muted block text-xs">
                  {target.configured ? `Ready · ${target.model}` : "No API key on the server"}
                  {target.configured && target.priced === false ? " · no price set, so its runs record no cost" : ""}
                  {target.verified_live ? "" : " · response format from documentation, not yet checked against a live answer"}
                </span>
              </span>
            </label>
          </li>
        ))}
      </ul>
      {unpriced.length ? (
        <p className="muted text-xs">
          Cost is worked out from a price per model. None is set for {unpriced.join(" or ")}, so those runs show
          their tokens and no cost. Prices are set on the server, in MODEL_PRICES (see .env.example), and apply to
          runs made after that.
        </p>
      ) : null}
      <div className="flex flex-wrap items-end gap-4">
        <label className="text-[13px] font-medium" htmlFor="observe-k">
          Runs per question, per engine
          <input id="observe-k" type="number" min={1} max={20} className={`${INPUT} w-28`} value={k} onChange={(e) => setK(Number(e.target.value))} />
        </label>
        <label className="text-[13px] font-medium" htmlFor="observe-cap">
          Daily limit of runs
          <input id="observe-cap" type="number" min={0} max={5000} className={`${INPUT} w-32`} value={cap} onChange={(e) => setCap(Number(e.target.value))} />
        </label>
      </div>
      <div className="flex items-start gap-1">
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-1" checked={forceSearch} onChange={(e) => setForceSearch(e.target.checked)} />
          <span>
            Make every observation search the web
            {forcible.length < usable.length ? (
              <span className="muted block text-xs">
                Applies to {forcible.map((target) => target.engine).join(" and ") || "no engine with a key"}; the others always decide for themselves.
              </span>
            ) : null}
          </span>
        </label>
        <InfoTip label="About forcing web search">
          <p>Left alone, an engine often answers from memory, and then there are no searches or sources to study.</p>
          <p>Ticked, each run shows what the engine finds when it does search, but no longer shows whether it would have searched unprompted.</p>
          <p>Runs made under the two settings are reported separately, never mixed.</p>
        </InfoTip>
      </div>
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-1" checked={schedule} onChange={(e) => setSchedule(e.target.checked)} />
        <span>
          Observe every question once a day
          <span className="muted block text-xs">
            Each day this queues {k} run{k === 1 ? "" : "s"} per question on {active} engine{active === 1 ? "" : "s"}, and
            stops at the daily limit. Every run calls a paid API. A worker must be running.
            {project.data?.next_observation_at
              ? ` Next batch: ${momentText(project.data.next_observation_at)}.`
              : ""}
          </span>
        </span>
      </label>
      {error ? <p role="alert" className="danger text-sm">{error}</p> : null}
      <div className="flex items-center gap-3">
        <Button type="submit" variant="default" disabled={save.isPending}><Check aria-hidden />Save</Button>
        <span className="muted text-sm" role="status">{saved}</span>
      </div>
    </form>
  );
}

/** The brands the project is compared with in answers and citations. */
export function CompetitorSettings({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const key = ["competitors", projectId];
  const competitors = useQuery({
    queryKey: key,
    queryFn: () => api<{ competitors: Competitor[] }>(`/api/v1/projects/${projectId}/competitors`),
  });
  const [name, setName] = useState("");
  const [aliases, setAliases] = useState("");
  const [domains, setDomains] = useState("");
  const [error, setError] = useState("");
  const done = () => {
    setError("");
    void queryClient.invalidateQueries({ queryKey: key });
  };
  const fail = (fallback: string) => (err: unknown) => setError(err instanceof ApiError ? err.message : fallback);

  const add = useMutation({
    mutationFn: () =>
      api(`/api/v1/projects/${projectId}/competitors`, {
        method: "POST",
        body: JSON.stringify({ name, aliases: list(aliases), domains: list(domains) }),
      }),
    onSuccess: () => {
      setName("");
      setAliases("");
      setDomains("");
      done();
    },
    onError: fail("Could not add the competitor"),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/api/v1/competitors/${id}`, { method: "DELETE" }),
    onSuccess: done,
    onError: fail("Could not remove the competitor"),
  });
  const [editing, setEditing] = useState<{ id: string; name: string; aliases: string; domains: string } | null>(null);
  const update = useMutation({
    mutationFn: (row: { id: string; name: string; aliases: string; domains: string }) =>
      api(`/api/v1/competitors/${row.id}`, {
        method: "PATCH",
        body: JSON.stringify({ name: row.name, aliases: list(row.aliases), domains: list(row.domains) }),
      }),
    onSuccess: () => {
      setEditing(null);
      done();
    },
    onError: fail("Could not save the competitor"),
  });
  const rows = competitors.data?.competitors ?? [];

  return (
    <section className="panel grid gap-4 p-5" aria-label="Competitors">
      <h2 className="flex items-center gap-1.5 text-sm font-medium">
        Competitors
        <InfoTip label="About competitors">
          <p>An answer that names or cites one of these is not open ground.</p>
          <p>A change here is applied to the answers already stored as well: they are measured again against the new list, with no engine call.</p>
        </InfoTip>
      </h2>
      {rows.length ? (
        <ul className="grid gap-2" aria-label="Competitor list">
          {rows.map((row) =>
            editing?.id === row.id ? (
              <li key={row.id} className="rounded-lg border p-3 text-sm">
                <form
                  className="grid gap-3 sm:grid-cols-3"
                  aria-label={`Edit ${row.name}`}
                  onSubmit={(event: FormEvent) => {
                    event.preventDefault();
                    update.mutate(editing);
                  }}
                >
                  <label className="text-[13px] font-medium" htmlFor={`competitor-name-${row.id}`}>
                    Name
                    <input id={`competitor-name-${row.id}`} className={INPUT} value={editing.name} onChange={(e) => setEditing({ ...editing, name: e.target.value })} />
                  </label>
                  <label className="text-[13px] font-medium" htmlFor={`competitor-aliases-${row.id}`}>
                    Other names, comma separated
                    <input id={`competitor-aliases-${row.id}`} className={INPUT} value={editing.aliases} onChange={(e) => setEditing({ ...editing, aliases: e.target.value })} />
                  </label>
                  <label className="text-[13px] font-medium" htmlFor={`competitor-domains-${row.id}`}>
                    Domains, comma separated
                    <input id={`competitor-domains-${row.id}`} className={INPUT} value={editing.domains} onChange={(e) => setEditing({ ...editing, domains: e.target.value })} placeholder="rival.com" />
                  </label>
                  <div className="flex items-center gap-2 sm:col-span-3">
                    <Button type="submit" variant="outline" disabled={!editing.name.trim() || update.isPending}><Check aria-hidden />Save</Button>
                    <Button type="button" variant="ghost" size="sm" onClick={() => setEditing(null)}><X aria-hidden />Cancel</Button>
                  </div>
                </form>
              </li>
            ) : (
              <li key={row.id} className="flex flex-wrap items-center gap-3 rounded-lg border p-3 text-sm">
                <span className="min-w-0 flex-1">
                  <span className="block font-medium">{row.name}</span>
                  <span className="muted block text-xs">
                    {[row.aliases.length ? `Also: ${row.aliases.join(", ")}` : "", row.domains.join(", ")].filter(Boolean).join(" · ") || "No other names or domains"}
                  </span>
                </span>
                <Button
                  type="button" variant="ghost" size="sm" aria-label={`Edit ${row.name}`}
                  onClick={() => setEditing({ id: row.id, name: row.name, aliases: row.aliases.join(", "), domains: row.domains.join(", ") })}
                ><Pencil aria-hidden />
                  Edit
                </Button>
                <Button type="button" variant="ghost" size="sm" aria-label={`Remove ${row.name}`} disabled={remove.isPending} onClick={() => remove.mutate(row.id)}><Trash2 aria-hidden />Remove</Button>
              </li>
            ),
          )}
        </ul>
      ) : competitors.isSuccess ? (
        <p className="muted text-sm">No competitors yet, so every answer counts as open ground.</p>
      ) : null}
      <form
        className="grid gap-3 sm:grid-cols-3"
        aria-label="Add competitor"
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          add.mutate();
        }}
      >
        <label className="text-[13px] font-medium" htmlFor="competitor-name">
          Name
          <input id="competitor-name" className={INPUT} value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="text-[13px] font-medium" htmlFor="competitor-aliases">
          Other names, comma separated
          <input id="competitor-aliases" className={INPUT} value={aliases} onChange={(e) => setAliases(e.target.value)} />
        </label>
        <label className="text-[13px] font-medium" htmlFor="competitor-domains">
          Domains, comma separated
          <input id="competitor-domains" className={INPUT} value={domains} onChange={(e) => setDomains(e.target.value)} placeholder="rival.com" />
        </label>
        <div className="sm:col-span-3">
          <Button type="submit" variant="outline" disabled={!name.trim() || add.isPending}><Plus aria-hidden />Add competitor</Button>
        </div>
      </form>
      {error ? <p role="alert" className="danger text-sm">{error}</p> : null}
    </section>
  );
}
