import { useQuery } from "@tanstack/react-query";
import { Menu, Search, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { NavLink, Outlet, useMatches } from "react-router";
import { api, setCsrf } from "@/api/client";
import { SectionIcon } from "@/components/sections";
import { SiteFavicon } from "@/components/SiteIcon";
import { AccountMenu, type Me } from "@/features/shell/AccountMenu";
import { CommandPalette, type CommandItem } from "@/features/shell/CommandPalette";
import { Button } from "@/components/Button";
import { AccountDialog } from "@/features/account/AccountDialog";

type Project = { id: string; name: string; website_url: string; description: string };
type Conversation = {
  id: string;
  title: string;
  parent_conversation_id?: string | null;
};

export function FixtureBanner({ show }: { show: boolean }) {
  if (!show) return null;
  return (
    <p role="status" className="notice border-b">
      Fixture mode. Answers on this server are scripted test data, not model output.
    </p>
  );
}

export function Shell() {
  const health = useQuery({
    queryKey: ["health"],
    queryFn: async () => {
      try {
        return await api<{ fixture_mode?: boolean }>("/api/v1/health/live");
      } catch {
        return { fixture_mode: false };
      }
    },
  });
  const projects = useQuery({
    queryKey: ["projects"],
    queryFn: () => api<{ projects: Project[] }>("/api/v1/projects"),
  });
  const me = useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      const me = await api<Me & { csrf_token: string }>("/api/v1/auth/me");
      setCsrf(me.csrf_token);
      return me;
    },
  });

  const projectId = useMatches()
    .map((match) => match.params.projectId)
    .find(Boolean);
  const conversations = useQuery({
    queryKey: ["conversations", projectId],
    enabled: Boolean(projectId),
    queryFn: () =>
      api<{ conversations: Conversation[] }>(`/api/v1/projects/${projectId}/conversations`),
  });
  const [menu, setMenu] = useState(false);
  const [palette, setPalette] = useState(false);
  const [account, setAccount] = useState<{ open: boolean; opener: HTMLElement | null }>({ open: false, opener: null });
  // What the search finds inside the open project. Read only once the search is opened; the keys are
  // the ones the pages themselves use, so a list already on screen is not fetched twice.
  const searching = palette && Boolean(projectId);
  const questions = useQuery({
    queryKey: ["questions", projectId],
    enabled: searching,
    queryFn: () => api<{ questions: { id: string; text: string; status: string }[] }>(`/api/v1/projects/${projectId}/questions`),
  });
  const experiments = useQuery({
    queryKey: ["experiments", projectId],
    enabled: searching,
    queryFn: () => api<{ experiments: { id: string; name: string }[] }>(`/api/v1/projects/${projectId}/experiments`),
  });
  const pathways = useQuery({
    queryKey: ["pathways", projectId],
    enabled: searching,
    queryFn: () => api<{ pathways: { id: string; need: { text: string } }[] }>(`/api/v1/projects/${projectId}/pathways`),
  });

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPalette((open) => !open);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  async function signOut() {
    for (const key of Object.keys(sessionStorage)) {
      if (key.startsWith("draft:")) sessionStorage.removeItem(key);
    }
    await api("/api/v1/auth/logout", { method: "POST" });
    setCsrf("");
    window.location.assign("/login");
  }

  const projectItems = projects.data?.projects ?? [];
  const conversationItems = conversations.data?.conversations ?? [];
  const commands: CommandItem[] = [
    { id: "projects", label: "Projects", hint: "Workspace", to: "/" },
    ...(projectId
      ? [
          { id: "home", label: "Project home", hint: "Workspace", to: `/projects/${projectId}` },
          { id: "discover", label: "Discover", hint: "Workspace", to: `/projects/${projectId}/discover` },
          { id: "questions", label: "Questions", hint: "Workspace", to: `/projects/${projectId}/questions` },
          { id: "sources", label: "Sources", hint: "Workspace", to: `/projects/${projectId}/sources` },
          { id: "pathways", label: "Pathways", hint: "Workspace", to: `/projects/${projectId}/pathways` },
          { id: "experiments", label: "Experiments", hint: "Workspace", to: `/projects/${projectId}/experiments` },
          { id: "outcomes", label: "Outcomes", hint: "Workspace", to: `/projects/${projectId}/outcomes` },
          {
            id: "new-experiment",
            label: "New experiment",
            hint: "Workspace",
            to: `/projects/${projectId}/experiments/new`,
          },
          {
            id: "conversations",
            label: "Explore",
            hint: "Workspace",
            to: `/projects/${projectId}/conversations`,
          },
          { id: "new", label: "New conversation", hint: "Workspace", to: `/projects/${projectId}/explore` },
          { id: "settings", label: "Project settings", hint: "Workspace", to: `/projects/${projectId}/settings` },
          {
            id: "worlds",
            label: "Worlds",
            hint: "Workspace",
            to: `/projects/${projectId}/worlds`,
          },
        ]
      : []),
    ...projectItems.map((project) => ({
      id: `project:${project.id}`,
      label: project.name,
      hint: "Project",
      to: `/projects/${project.id}`,
    })),
    ...conversationItems.map((conversation) => ({
      id: `conversation:${conversation.id}`,
      label: conversation.title,
      hint: "Conversation",
      to: `/projects/${projectId}/conversations/${conversation.id}`,
    })),
    ...(projectId
      ? [
          ...(questions.data?.questions ?? []).filter((question) => question.status === "accepted").map((question) => ({
            id: `question:${question.id}`,
            label: question.text,
            hint: "Question",
            to: `/projects/${projectId}/questions/${question.id}`,
          })),
          ...(experiments.data?.experiments ?? []).map((experiment) => ({
            id: `experiment:${experiment.id}`,
            label: experiment.name,
            hint: "Experiment",
            to: `/projects/${projectId}/experiments/${experiment.id}`,
          })),
          ...(pathways.data?.pathways ?? []).map((pathway) => ({
            id: `pathway:${pathway.id}`,
            label: pathway.need.text,
            hint: "Pathway",
            to: `/projects/${projectId}/pathways/${pathway.id}`,
          })),
        ]
      : []),
  ];

  return (
    <div className="grid h-dvh overflow-hidden md:max-[1279px]:grid-cols-[64px_1fr] min-[1280px]:grid-cols-[232px_1fr]">
      <aside className="rail-collapse hidden min-h-0 md:flex md:flex-col" aria-label="Workspace">
        <div className="flex h-16 items-center gap-2 px-4 md:max-[1279px]:justify-center md:max-[1279px]:px-2">
          <span className="brand-mark" aria-hidden>
            <img src="/georilla-mark.svg" alt="" width={20} height={25} />
          </span>
          <span className="rail-label grid leading-tight">
            <span className="text-[15px] font-medium tracking-[-0.02em] text-[var(--rail-strong)]">GeoRilla</span>
            <span className="text-[11px] text-[var(--rail-muted)]">Research workspace</span>
          </span>
        </div>
        <nav
          aria-label="Workspace"
          className="flex min-h-0 flex-1 flex-col gap-1 overflow-auto px-2 text-sm"
        >
          <RailTip label="Search">
            <button
              type="button"
              className="rail-link"
              aria-keyshortcuts="Control+K"
              onClick={() => setPalette(true)}
            >
              <Search aria-hidden size={16} />
              <span className="rail-label min-w-0 flex-1 truncate text-left">Search</span>
              <span className="rail-hint text-xs text-[var(--rail-muted)]" aria-hidden>
                Ctrl K
              </span>
            </button>
          </RailTip>
          <RailLink to="/" end label="Projects" icon={<SectionIcon section="projects" />} />
          {projectItems.map((project) => (
            <div key={project.id} className="contents">
              <RailLink
                to={`/projects/${project.id}`}
                end
                label={project.name}
                icon={<SiteFavicon projectId={project.id} name={project.name} />}
                markActive={false}
                railExtra={project.id !== projectId}
              />
              {project.id === projectId ? <ProjectSections projectId={projectId} /> : null}
            </div>
          ))}
          {projectId && !projectItems.some((project) => project.id === projectId) ? (
            <ProjectSections projectId={projectId} />
          ) : null}
        </nav>
        <div className="border-t border-[var(--rail-edge)] p-2">
          <AccountMenu me={me.data} onAccount={(opener) => setAccount({ open: true, opener })} onSignOut={() => void signOut()} />
        </div>
      </aside>
      <div className="flex min-h-0 min-w-0 flex-col">
        <header className="flex h-14 items-center gap-3 border-b border-[var(--border)] bg-[var(--surface)] px-4 md:hidden">
          <span className="brand-mark" aria-hidden>
            <img src="/georilla-mark.svg" alt="" width={20} height={25} />
          </span>
          <Button type="button" variant="outline" onClick={() => setMenu(true)}><Menu aria-hidden />
            Menu
          </Button>
          <Button
            type="button"
            variant="outline"
            aria-keyshortcuts="Control+K"
            onClick={() => setPalette(true)}
          ><Search aria-hidden />
            Search
          </Button>
        </header>
        {menu ? (
          <div
            className="fixed inset-0 z-30 bg-[var(--background)] p-4 md:hidden"
            role="dialog"
            aria-label="Workspace menu"
          >
            <Button type="button" variant="outline" className="mb-4 icon-plain" onClick={() => setMenu(false)}><X aria-hidden />
              Close
            </Button>
            <nav className="grid gap-1 text-sm" aria-label="Workspace">
              <NavLink className="nav-row" to="/" end onClick={() => setMenu(false)}>
                Projects
              </NavLink>
              {projectItems.map((project) => (
                <div key={project.id} className="contents">
                  <NavLink
                    className="nav-row"
                    to={`/projects/${project.id}`}
                    end
                    onClick={() => setMenu(false)}
                  >
                    {project.name}
                  </NavLink>
                  {project.id === projectId ? (
                    <ProjectSections
                      projectId={projectId}
                      variant="menu"
                      onNavigate={() => setMenu(false)}
                    />
                  ) : null}
                </div>
              ))}
              {projectId && !projectItems.some((project) => project.id === projectId) ? (
                <ProjectSections
                  projectId={projectId}
                  variant="menu"
                  onNavigate={() => setMenu(false)}
                />
              ) : null}
              <div className="mt-4 border-t pt-3">
                <AccountMenu variant="menu" me={me.data} onAccount={(opener) => { setMenu(false); setAccount({ open: true, opener }); }} onSignOut={() => void signOut()} />
              </div>
            </nav>
          </div>
        ) : null}
        <main className="flex min-h-0 flex-1 flex-col">
          {health.data?.fixture_mode ? (
            <p role="status" className="notice border-b">
              Fixture mode. Answers on this server are scripted test data, not model output.
            </p>
          ) : null}
          <Outlet />
        </main>
      </div>
      <CommandPalette open={palette} items={commands} onClose={() => setPalette(false)} />
      <AccountDialog open={account.open} returnTo={account.opener} onClose={() => setAccount((now) => ({ ...now, open: false }))} />
    </div>
  );
}

function ProjectSections({
  projectId,
  variant = "rail",
  onNavigate,
}: {
  projectId: string;
  variant?: "rail" | "menu";
  onNavigate?: () => void;
}) {
  const items = [
    { to: "", label: "Home", icon: <SectionIcon section="home" /> },
    { to: "discover", label: "Discover", icon: <SectionIcon section="discover" /> },
    { to: "questions", label: "Questions", icon: <SectionIcon section="questions" /> },
    { to: "sources", label: "Sources", icon: <SectionIcon section="sources" /> },
    { to: "pathways", label: "Pathways", icon: <SectionIcon section="pathways" /> },
    { to: "experiments", label: "Experiments", icon: <SectionIcon section="experiments" /> },
    { to: "outcomes", label: "Outcomes", icon: <SectionIcon section="outcomes" /> },
    { to: "worlds", label: "Worlds", icon: <SectionIcon section="worlds" /> },
    { to: "conversations", label: "Explore", icon: <SectionIcon section="explore" /> },
    { to: "settings", label: "Settings", icon: <SectionIcon section="settings" /> },
  ];
  return (
    <>
      {items.map((item) =>
        variant === "menu" ? (
          <NavLink
            key={item.to}
            className="nav-row nav-nested"
            to={item.to ? `/projects/${projectId}/${item.to}` : `/projects/${projectId}`}
            end={!item.to}
            onClick={onNavigate}
          >
            {item.label}
          </NavLink>
        ) : (
          <RailLink
            key={item.to}
            nested
            to={item.to ? `/projects/${projectId}/${item.to}` : `/projects/${projectId}`}
            end={!item.to}
            label={item.label}
            icon={item.icon}
            onClick={onNavigate}
          />
        ),
      )}
    </>
  );
}

function RailLink({
  to,
  end,
  label,
  icon,
  onClick,
  markActive = true,
  railExtra = false,
  nested = false,
}: {
  to: string;
  end?: boolean;
  label: string;
  icon: ReactNode;
  onClick?: () => void;
  markActive?: boolean;
  railExtra?: boolean;
  nested?: boolean;
}) {
  return (
    <RailTip label={label} extra={railExtra}>
      <NavLink
        to={to}
        end={end}
        onClick={onClick}
        className={({ isActive }) =>
          `rail-link ${nested ? "rail-nested" : ""} ${markActive && isActive ? "rail-active" : ""}`
        }
      >
        {icon}
        <span className="rail-label min-w-0 flex-1 truncate">{label}</span>
      </NavLink>
    </RailTip>
  );
}

function RailTip({
  label,
  extra = false,
  children,
}: {
  label: string;
  extra?: boolean;
  children: ReactNode;
}) {
  const anchor = useRef<HTMLSpanElement>(null);
  const [tip, setTip] = useState<{ top: number; left: number } | null>(null);

  function show() {
    const box = anchor.current?.getBoundingClientRect();
    if (!box) return;
    setTip({ top: box.top + box.height / 2, left: box.right + 8 });
  }

  return (
    <span
      ref={anchor}
      className={`relative flex min-w-0 ${extra ? "rail-extra" : ""}`}
      onMouseEnter={show}
      onMouseLeave={() => setTip(null)}
      onFocus={show}
      onBlur={() => setTip(null)}
    >
      {children}
      {tip ? (
        <span
          role="tooltip"
          style={{ top: tip.top, left: tip.left }}
          className="rail-tooltip pointer-events-none fixed z-20 -translate-y-1/2 whitespace-nowrap rounded-lg bg-[#12151a] px-2 py-1 text-xs text-white"
        >
          {label}
        </span>
      ) : null}
    </span>
  );
}
