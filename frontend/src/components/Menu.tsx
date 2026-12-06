import { Check } from "lucide-react";
import { DropdownMenu as Primitive } from "radix-ui";
import type { ComponentProps, ReactNode } from "react";
import { cn } from "@/lib/utils";

/** A small menu that opens from a button. Built on Radix DropdownMenu, which handles the arrow
 *  keys, Escape, focus return and keeping the menu inside the window. */
export const Menu = Primitive.Root;
export const MenuTrigger = Primitive.Trigger;
export const MenuRadioGroup = Primitive.RadioGroup;

export function MenuContent({ className, children, ...props }: ComponentProps<typeof Primitive.Content>) {
  return (
    <Primitive.Portal>
      <Primitive.Content sideOffset={6} collisionPadding={8} className={cn("menu", className)} {...props}>
        {children}
      </Primitive.Content>
    </Primitive.Portal>
  );
}

export function MenuItem({ className, danger, ...props }: ComponentProps<typeof Primitive.Item> & { danger?: boolean }) {
  return <Primitive.Item className={cn("menu-item", danger && "menu-item-danger", className)} {...props} />;
}

export function MenuRadioItem({ className, children, ...props }: ComponentProps<typeof Primitive.RadioItem> & { children: ReactNode }) {
  return (
    <Primitive.RadioItem className={cn("menu-item", className)} {...props}>
      {children}
      <Primitive.ItemIndicator><Check aria-hidden size={14} /></Primitive.ItemIndicator>
    </Primitive.RadioItem>
  );
}
