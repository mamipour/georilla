import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

export type Tone = "neutral" | "success" | "warning" | "danger" | "info";

/** A status word's colour, for experiments. */
export const EXPERIMENT_STATUS_TONE: Record<string, Tone> = { draft: "info", running: "warning", finished: "neutral", stopped: "danger" };

/** Every small label in the app, in three kinds:
 *  - status: the state of a thing (Live, Running, Supported). A dot and a word on a soft tint.
 *  - tag: what kind of thing it is (From a need, Indirect, Suggested). Neutral grey, square corners.
 *  - simulated: a figure that comes from the simulator. Plum with a dashed edge, like the chart line.
 *  Other props (ref, events) pass through, so a badge can be a tooltip trigger. */
export function Badge({ kind = "status", tone = "neutral", className, ...props }: ComponentProps<"span"> & { kind?: "status" | "tag" | "simulated"; tone?: Tone }) {
  return (
    <span
      {...props}
      className={cn("badge", kind === "status" && ["badge-status", `tone-${tone}`], kind === "tag" && "badge-tag", kind === "simulated" && "badge-sim", className)}
    />
  );
}
