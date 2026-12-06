import { Dialog as Primitive } from "radix-ui";
import type { ComponentProps, ReactNode } from "react";
import { cn } from "@/lib/utils";

/** A modal window. Built on Radix Dialog: focus stays inside while it is open, Escape and a click
 *  outside close it, and focus returns to where it was. */
export function Dialog({
  open, onClose, label, labelledBy, className, top = false, children, ...props
}: {
  open: boolean;
  onClose: () => void;
  label?: string;
  labelledBy?: string;
  className?: string;
  /** Near the top of the window instead of centred, as a search box is. */
  top?: boolean;
  children: ReactNode;
} & Omit<ComponentProps<typeof Primitive.Content>, "children" | "className">) {
  return (
    <Primitive.Root open={open} onOpenChange={(next) => { if (!next) onClose(); }}>
      <Primitive.Portal>
        <Primitive.Overlay className={cn("dialog-overlay", top && "dialog-overlay-top")}>
          <Primitive.Content
            aria-label={label}
            aria-labelledby={labelledBy}
            aria-describedby={undefined}
            className={cn("dialog panel", className)}
            {...props}
          >
            {children}
          </Primitive.Content>
        </Primitive.Overlay>
      </Primitive.Portal>
    </Primitive.Root>
  );
}

export const DialogTitle = Primitive.Title;
export const DialogClose = Primitive.Close;
