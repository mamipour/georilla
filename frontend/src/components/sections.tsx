import type { LucideIcon } from "lucide-react";
import { ClipboardCheck, Compass, FlaskConical, Globe, HelpCircle, House, LayoutGrid, Link2, MessageSquare, Settings, Waypoints } from "lucide-react";

/** Each section's icon, shared by the navigation and the section's own heading. */
export const SECTION_ICONS = {
  projects: LayoutGrid,
  home: House,
  discover: Compass,
  questions: HelpCircle,
  sources: Link2,
  pathways: Waypoints,
  experiments: FlaskConical,
  outcomes: ClipboardCheck,
  worlds: Globe,
  explore: MessageSquare,
  settings: Settings,
} satisfies Record<string, LucideIcon>;

export type Section = keyof typeof SECTION_ICONS;

/** A section page's heading, with the icon the navigation shows for it. */
export function PageHeading({ section, className = "", children }: { section: Section; className?: string; children: React.ReactNode }) {
  const Icon = SECTION_ICONS[section];
  return (
    <h1 className={`page-title page-heading ${className}`}>
      <span className="page-icon" aria-hidden><Icon size={20} strokeWidth={1.75} /></span>
      <span className="min-w-0">{children}</span>
    </h1>
  );
}

/** The section's icon at navigation size. */
export function SectionIcon({ section, size = 16 }: { section: Section; size?: number }) {
  const Icon = SECTION_ICONS[section];
  return <Icon aria-hidden size={size} />;
}
