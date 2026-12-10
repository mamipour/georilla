import { X } from "lucide-react";
import { Link } from "react-router";
import { buttonVariants } from "@/components/Button";
import { Dialog, DialogClose, DialogTitle } from "@/components/Dialog";
import { CompetitorSettings, EngineSettings } from "@/features/observe/ObserveSettings";
import { useUrlModal } from "@/lib/urlModal";

/** The address parameter that opens one settings section in place: ?settings=competitors or ?settings=engines. */
export const SETTINGS_PARAM = "settings";

const TITLE = { competitors: "Competitors", engines: "AI engines and the daily schedule" } as const;

/** One section of Settings, opened from the page that asked for it, so the fix happens where the need was seen.
 *  The same components as the Settings page, so both always agree. */
export function SettingsDialog({ projectId }: { projectId: string }) {
  const { value, close } = useUrlModal(SETTINGS_PARAM);
  const section = value === "competitors" || value === "engines" ? value : null;
  return (
    <Dialog open={Boolean(section)} onClose={close} labelledBy="settings-dialog-title" className="settings-dialog relative grid max-w-[640px] gap-3 p-6">
      <DialogTitle id="settings-dialog-title" className="sr-only">{section ? TITLE[section] : "Settings"}</DialogTitle>
      <DialogClose className={buttonVariants({ variant: "ghost", size: "icon-sm", className: "icon-plain absolute top-5 right-5" })} aria-label="Close"><X aria-hidden /></DialogClose>
      {section === "competitors" ? <CompetitorSettings projectId={projectId} /> : null}
      {section === "engines" ? <EngineSettings projectId={projectId} /> : null}
      <p className="text-sm">
        <Link className="link" to={`/projects/${projectId}/settings`}>All settings</Link>
      </p>
    </Dialog>
  );
}
