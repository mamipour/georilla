import { cva, type VariantProps } from "class-variance-authority";
import { Slot } from "radix-ui";
import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

/** Every button in the app, after shadcn/ui's Button: a few variants and sizes, nothing else.
 *
 *  - default: the one main action on a screen (filled blue).
 *  - outline: any other action that stands on its own.
 *  - ghost: actions inside cards, rows, toolbars and menus.
 *  - destructive: archive, delete, revoke, remove (red).
 *  - link: an action that reads as text.
 *
 *  Sizes: default (32px) for most actions, sm (28px) for quiet actions inside cards and rows,
 *  lg (40px) rarely, and icon / icon-sm for a button that is only an icon (give it an aria-label).
 *  An icon goes before the label; it is sized here, so pass lucide icons without a size. */
export const buttonVariants = cva(
  [
    "inline-flex shrink-0 cursor-pointer items-center justify-center gap-1.5 whitespace-nowrap rounded-full border border-transparent",
    "text-sm font-medium transition-[background-color,border-color] duration-150 select-none",
    "disabled:pointer-events-none disabled:opacity-50",
    "[&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  ],
  {
    variants: {
      variant: {
        default: "bg-[var(--primary)] text-[var(--primary-foreground)] shadow-[inset_0_1px_0_rgba(255,255,255,0.2)] hover:bg-[var(--primary-press)]",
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
};

export function Button({ className, variant, size, asChild = false, ...props }: ButtonProps) {
  const Component = asChild ? Slot.Root : "button";
  return <Component data-slot="button" className={cn(buttonVariants({ variant, size }), className)} {...props} />;
}
