import { Info } from "lucide-react";
import { Popover, Tooltip as Primitive } from "radix-ui";
import type { ReactElement, ReactNode } from "react";
import { cn } from "@/lib/utils";

/** A short hint on hover or keyboard focus, for a button or a tag. Built on Radix Tooltip.
 *  The child must be one element that can take focus or a ref (a Button, a span with tabIndex). */
export function Tooltip({ content, side = "top", children }: { content: ReactNode; side?: "top" | "bottom" | "left" | "right"; children: ReactElement }) {
  if (!content) return children;
  return (
    <Primitive.Provider delayDuration={250} skipDelayDuration={150}>
      <Primitive.Root>
        <Primitive.Trigger asChild>{children}</Primitive.Trigger>
        <Primitive.Portal>
          <Primitive.Content side={side} sideOffset={6} collisionPadding={8} className="tip">
            {content}
          </Primitive.Content>
        </Primitive.Portal>
      </Primitive.Root>
    </Primitive.Provider>
  );
}

/** An ⓘ that opens a longer explanation on click or tap, so it works on phones too. Built on Radix Popover. */
export function InfoTip({ label, children, className }: { label: string; children: ReactNode; className?: string }) {
  return (
    <Popover.Root>
      <Popover.Trigger className={cn("info-tip-trigger", className)} aria-label={label}>
        <Info aria-hidden size={15} />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content side="bottom" align="start" sideOffset={6} collisionPadding={12} className="info-tip" aria-label={label}>
          {children}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
