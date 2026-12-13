import { cva, type VariantProps } from "class-variance-authority";
import { Slot } from "radix-ui";
import { Children, isValidElement, type ComponentProps, type ReactNode } from "react";
import { Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";

/** Every button in the app, after shadcn/ui's Button: a few variants and sizes, nothing else.
 *
 *  - default: the one main action in a section (filled blue; grey until it can be used).
 *  - tinted: an action repeated on every row, such as Accept (soft blue).
 *  - secondary: the second choice beside a main action, such as Cancel or Reject (soft grey).
 *  - outline: toolbar and header actions.
 *  - ghost: actions inside cards, rows, toolbars and menus.
 *  - destructive: archive, delete, revoke, remove (red).
 *  - link: an action that reads as text.
 *
 *  Sizes: default (32px) for most actions, sm (28px) for quiet actions inside cards and rows,
 *  lg (40px) rarely, and icon / icon-sm for a button that is only an icon (give it an aria-label).
 *  An icon goes before the label; it is sized here, so pass lucide icons without a size. */
export const buttonVariants = cva(
  [
    "inline-flex shrink-0 cursor-pointer items-center justify-center gap-1.5 whitespace-nowrap rounded-lg border border-transparent",
    "text-sm font-medium transition-[background-color,border-color] duration-150 select-none",
    "disabled:pointer-events-none disabled:opacity-50",
    "[&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  ],
  {
    variants: {
      variant: {
        // Not ready yet, it is plain grey: a faded blue reads as ready on a white page. While it is
        // working (aria-busy) it keeps its blue.
        default: "bg-[var(--button-primary)] text-[var(--button-primary-text)] shadow-[inset_0_1px_0_rgba(255,255,255,0.2)] hover:bg-[var(--button-primary-hover)] disabled:not-aria-busy:bg-[var(--neutral-soft-hover)] disabled:not-aria-busy:text-[var(--muted)] disabled:not-aria-busy:opacity-70 disabled:not-aria-busy:shadow-none",
        tinted: "bg-[var(--primary-soft)] text-[var(--primary)] hover:bg-[var(--primary-soft-hover)]",
        secondary: "bg-[var(--neutral-soft)] text-[var(--foreground)] hover:bg-[var(--neutral-soft-hover)]",
        outline: "border-[var(--border)] bg-[var(--surface)] text-[var(--foreground)] hover:bg-[var(--hover)]",
        ghost: "text-[var(--muted)] hover:bg-[var(--quiet-hover)] hover:text-[var(--foreground)]",
        destructive: "border-[var(--danger-border)] bg-[var(--surface)] text-[var(--destructive)] hover:bg-[var(--danger-soft)]",
        link: "h-auto px-0 text-[var(--primary)] underline-offset-4 hover:underline",
      },
      size: {
        default: "h-8 px-3.5",
        sm: "h-7 px-2.5 text-[13px] [&_svg:not([class*='size-'])]:size-3.5",
        lg: "h-10 px-5",
        icon: "size-8",
        "icon-sm": "size-7 [&_svg:not([class*='size-'])]:size-3.5",
      },
    },
    compoundVariants: [
      { variant: "link", className: "h-auto px-0" },
    ],
    defaultVariants: { variant: "default", size: "default" },
  },
);

export type ButtonProps = ComponentProps<"button"> & VariantProps<typeof buttonVariants> & {
  /** Style a child (a router Link, say) as the button instead of rendering a <button>. */
  asChild?: boolean;
  /** Working: a spinner takes the icon's place and the button is disabled, at the same width. */
  busy?: boolean;
};

export function Button({ className, variant, size, asChild = false, busy = false, disabled, children, ...props }: ButtonProps) {
  if (asChild) return <Slot.Root data-slot="button" className={cn(buttonVariants({ variant, size }), className)} {...props}>{children}</Slot.Root>;
  return (
    <button data-slot="button" className={cn(buttonVariants({ variant, size }), className)} disabled={disabled || busy} aria-busy={busy || undefined} {...props}>
      {busy ? <BusyChildren>{children}</BusyChildren> : children}
    </button>
  );
}

/** Swaps the leading icon for a spinner and keeps the label. */
function BusyChildren({ children }: { children: ReactNode }) {
  const items = Children.toArray(children);
  const first = items[0];
  const hasIcon = isValidElement(first) && typeof first.type !== "string";
  return <><Loader2 aria-hidden className="animate-spin" />{hasIcon ? items.slice(1) : items}</>;
}
