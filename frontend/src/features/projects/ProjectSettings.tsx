import { Check } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { useParams } from "react-router";
import { api, ApiError } from "@/api/client";
import { CompetitorSettings, EngineSettings } from "@/features/observe/ObserveSettings";
import { ShareLinkSettings } from "@/features/validate/ShareLinks";
import { PageHeading } from "@/components/sections";
import { Button } from "@/components/Button";
import { InfoTip } from "@/components/Tooltip";

type Project = {
  id: string;
  name: string;
  website_url: string;
  description: string;
  aliases: string[];
  extra_domains: string[];
};

const INPUT = "mt-1.5 h-10 w-full rounded-lg border bg-[var(--surface)] px-3 text-sm";
const AREA = "mt-1.5 min-h-20 w-full rounded-lg border bg-[var(--surface)] px-3 py-2 text-sm";
const lines = (value: string) => value.split("\n").map((line) => line.trim()).filter(Boolean);

export function ProjectSettings() {
  const { projectId = "" } = useParams();
  const queryClient = useQueryClient();
  const project = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => api<Project>(`/api/v1/projects/${projectId}`),
  });
  const [name, setName] = useState("");
  const [aliases, setAliases] = useState("");
  const [domains, setDomains] = useState("");
  const [saved, setSaved] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!project.data) return;
    setName(project.data.name);
    setAliases(project.data.aliases.join("\n"));
    setDomains(project.data.extra_domains.join("\n"));
  }, [project.data]);

  const save = useMutation({
    mutationFn: () =>
      api<Project>(`/api/v1/projects/${projectId}`, {
        method: "PATCH",
        body: JSON.stringify({ name, aliases: lines(aliases), extra_domains: lines(domains) }),
      }),
    onSuccess: () => {
      setError("");
      setSaved("Saved.");
      void queryClient.invalidateQueries({ queryKey: ["project", projectId] });
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
    onError: (err) => {
      setSaved("");
      setError(err instanceof ApiError ? err.message : "Could not save");
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    save.mutate();
  }

  return (
    <div className="page">
      <div className="page-narrow">
        <PageHeading section="settings">Settings</PageHeading>
        <form onSubmit={onSubmit} className="panel grid gap-4 p-5" aria-label="Brand">
          <h2 className="flex items-center gap-1.5 text-sm font-medium">
            Brand
            <InfoTip label="About brand names and domains">
              <p>These decide what counts as you in every result: an answer mentions you when it uses one of these names, and a citation is yours when it points at one of these domains.</p>
            </InfoTip>
          </h2>
          <label className="text-[13px] font-medium" htmlFor="brand-name">
            Brand name
            <input id="brand-name" className={INPUT} value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label className="text-[13px] font-medium" htmlFor="brand-aliases">
            Other names, one per line
            <textarea id="brand-aliases" className={AREA} value={aliases} onChange={(e) => setAliases(e.target.value)} placeholder={"Acme CRM\nAcme Inc"} />
          </label>
          <p className="text-sm">Website: <strong>{project.data?.website_url ?? "…"}</strong></p>
          <label className="text-[13px] font-medium" htmlFor="brand-domains">
            Other domains, one per line
            <textarea id="brand-domains" className={AREA} value={domains} onChange={(e) => setDomains(e.target.value)} placeholder={"docs.acme.com\ngetacme.io"} />
          </label>
          {error ? <p role="alert" className="danger text-sm">{error}</p> : null}
          <div className="flex items-center gap-3">
            <Button type="submit" variant="default" disabled={!name.trim() || save.isPending}><Check aria-hidden />Save</Button>
            <span className="muted text-sm" role="status">{saved}</span>
          </div>
        </form>
        <CompetitorSettings projectId={projectId} />
        <EngineSettings projectId={projectId} />
        <ShareLinkSettings projectId={projectId} />
      </div>
    </div>
  );
}
