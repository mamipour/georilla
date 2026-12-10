import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/api/client";

type Site = { title: string | null; icon: string | null };

/** The project's site as its own home page names and draws it. Read once, then kept. */
export function useSite(projectId: string) {
  return useQuery({
    queryKey: ["project-site", projectId],
    queryFn: () => api<Site>(`/api/v1/projects/${projectId}/site`),
    staleTime: 60 * 60 * 1000,
    retry: false,
    enabled: Boolean(projectId),
  });
}

/** The site's icon in a tile; the project's first letter when the site gives none. */
export function SiteIcon({ projectId, name }: { projectId: string; name: string }) {
  const site = useSite(projectId);
  const [broken, setBroken] = useState(false);
  const icon = broken ? null : site.data?.icon;
  return (
    <span className="site-icon" aria-hidden>
      {icon ? <img src={icon} alt="" width={20} height={20} onError={() => setBroken(true)} /> : name.trim().charAt(0).toUpperCase()}
    </span>
  );
}

/** The site's icon at navigation size; the project's first letter in a small square when it has none. */
export function SiteFavicon({ projectId, name }: { projectId: string; name: string }) {
  const site = useSite(projectId);
  const [broken, setBroken] = useState(false);
  const icon = broken ? null : site.data?.icon;
  if (icon) return <img className="site-favicon" src={icon} alt="" aria-hidden width={16} height={16} onError={() => setBroken(true)} />;
  return <span className="site-favicon site-favicon-letter" aria-hidden>{name.trim().charAt(0).toUpperCase() || "?"}</span>;
}
