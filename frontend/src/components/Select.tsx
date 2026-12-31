import { Check, ChevronDown, ChevronUp } from "lucide-react";
import { Select as Primitive } from "radix-ui";
import { cn } from "@/lib/utils";

export type SelectOption = { value: string; label: string; group?: string };

/** One choice from a list. Built on Radix Select: it handles the keyboard, type-ahead, focus and
 *  keeping the open list inside the window. An empty `value` shows the placeholder. */
export function Select({
  id,
  value,
  options,
  onChange,
  placeholder = "Choose",
  block = false,
  className,
  label,
}: {
  id?: string;
  value: string;
  options: readonly SelectOption[];
  onChange: (value: string) => void;
  placeholder?: string;
  block?: boolean;
  className?: string;
  /** The name read out for the select when no visible label points at it. */
  label?: string;
}) {
  const selected = options.find((option) => option.value === value);
  // Consecutive options that name the same group are listed under its heading.
  const sections: { group?: string; options: SelectOption[] }[] = [];
  for (const option of options) {
    const last = sections[sections.length - 1];
    if (last && last.group === option.group) last.options.push(option);
    else sections.push({ group: option.group, options: [option] });
  }

  return (
    <Primitive.Root value={selected ? value : ""} onValueChange={onChange}>
      <Primitive.Trigger id={id} aria-label={label} className={cn("select-trigger", block && "select-block", className)}>
        <span className="select-value min-w-0 truncate">
          <Primitive.Value placeholder={placeholder}>{selected?.label}</Primitive.Value>
        </span>
        <Primitive.Icon asChild>
          <ChevronDown aria-hidden size={16} className="shrink-0 opacity-70" />
        </Primitive.Icon>
      </Primitive.Trigger>
      <Primitive.Portal>
        <Primitive.Content className="select-menu" position="popper" sideOffset={4} align="start" collisionPadding={8}>
          <Primitive.ScrollUpButton className="select-scroll"><ChevronUp aria-hidden size={14} /></Primitive.ScrollUpButton>
          <Primitive.Viewport className="select-viewport">
            {sections.map((section, index) => {
              const items = section.options.map((option) => (
                <Primitive.Item key={option.value} value={option.value} className="select-option">
                  <Primitive.ItemText>{option.label}</Primitive.ItemText>
                  <Primitive.ItemIndicator className="shrink-0"><Check aria-hidden size={14} /></Primitive.ItemIndicator>
                </Primitive.Item>
              ));
              return section.group ? (
                <Primitive.Group key={`${section.group}-${index}`}>
                  <Primitive.Label className="select-group">{section.group}</Primitive.Label>
                  {items}
                </Primitive.Group>
              ) : (
                items
              );
            })}
          </Primitive.Viewport>
          <Primitive.ScrollDownButton className="select-scroll"><ChevronDown aria-hidden size={14} /></Primitive.ScrollDownButton>
        </Primitive.Content>
      </Primitive.Portal>
    </Primitive.Root>
  );
}
