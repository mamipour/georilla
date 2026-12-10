import { Dialog as Primitive } from "radix-ui";
import { useLayoutEffect, useRef, type ComponentProps, type ReactNode } from "react";
import { cn } from "@/lib/utils";

/** A modal window. Built on Radix Dialog: focus stays inside while it is open, Escape and a click
 *  outside close it, and focus returns to where it was. */
/** Radix returns focus only to its own Trigger. These dialogs are opened by ordinary links and buttons,
 *  so remember what had focus when one opened and give focus back to it on close. */
function useReturnFocus(open: boolean) {
  const opener = useRef<HTMLElement | null>(null);
  useLayoutEffect(() => {
    if (open && document.activeElement instanceof HTMLElement && document.activeElement !== document.body) opener.current = document.activeElement;
  }, [open]);
  return (event: Event) => {
    const target = opener.current;
    opener.current = null;
    if (target?.isConnected) {
      event.preventDefault();
      target.focus();
    }
  };
}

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
  const returnFocus = useReturnFocus(open);
  return (
    <Primitive.Root open={open} onOpenChange={(next) => { if (!next) onClose(); }}>
      <Primitive.Portal>
        <Primitive.Overlay className={cn("dialog-overlay", top && "dialog-overlay-top")}>
          <Primitive.Content
            aria-label={label}
            aria-labelledby={labelledBy}
            aria-describedby={undefined}
            className={cn("dialog panel", className)}
            onCloseAutoFocus={returnFocus}
            {...props}
          >
            {children}
          </Primitive.Content>
        </Primitive.Overlay>
      </Primitive.Portal>
    </Primitive.Root>
  );
}

/** A panel that slides in from the right, for looking at one item of a list without leaving it.
 *  The same Radix Dialog underneath: focus stays inside, Escape closes it, focus goes back. */
export function Sheet({
  open, onClose, labelledBy, className, children, ...props
}: {
  open: boolean;
  onClose: () => void;
  labelledBy: string;
  className?: string;
  children: ReactNode;
} & Omit<ComponentProps<typeof Primitive.Content>, "children" | "className">) {
  const returnFocus = useReturnFocus(open);
  return (
    <Primitive.Root open={open} onOpenChange={(next) => { if (!next) onClose(); }}>
      <Primitive.Portal>
        <Primitive.Overlay className="sheet-overlay" />
        <Primitive.Content aria-labelledby={labelledBy} aria-describedby={undefined} className={cn("sheet", className)} onCloseAutoFocus={returnFocus} {...props}>
          {children}
        </Primitive.Content>
      </Primitive.Portal>
    </Primitive.Root>
  );
}

export const DialogTitle = Primitive.Title;
export const DialogClose = Primitive.Close;
