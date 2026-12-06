import { Check, ChevronDown } from "lucide-react";
import { useEffect, useId, useLayoutEffect, useRef, useState, type CSSProperties, type KeyboardEvent } from "react";
import { cn } from "@/lib/utils";

export type SelectOption = { value: string; label: string; group?: string };

export function Select({
  id,
  value,
  options,
  onChange,
  placeholder = "Choose",
  block = false,
  className,
}: {
  id?: string;
  value: string;
  options: readonly SelectOption[];
  onChange: (value: string) => void;
  placeholder?: string;
  block?: boolean;
  className?: string;
}) {
  const listId = useId();
  const root = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const selectedIndex = Math.max(0, options.findIndex((option) => option.value === value));
  const [active, setActive] = useState(selectedIndex);
  const selected = options.find((option) => option.value === value);

  useEffect(() => {
    if (!open) return;
    setActive(selectedIndex);
    function onPointer(event: MouseEvent) {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onPointer);
    return () => document.removeEventListener("mousedown", onPointer);
  }, [open, selectedIndex]);

  // Where the open menu goes: it stays inside the window, opening upward when the trigger sits near
  // the bottom, and lining up with the trigger's right edge, or moving left, when it would pass the
  // right edge.
  const menu = useRef<HTMLDivElement>(null);
  const [place, setPlace] = useState<{ up: boolean; end: boolean; shift: number; maxHeight: number } | null>(null);
  useLayoutEffect(() => {
    if (!open || !root.current || !menu.current) {
      setPlace(null);
      return;
    }
    const trigger = root.current.getBoundingClientRect();
    const below = window.innerHeight - trigger.bottom - 12;
    const above = trigger.top - 12;
    const up = below < 160 && above > below;
    const width = menu.current.getBoundingClientRect().width;
    const edge = document.documentElement.clientWidth - 8;
    const fits = trigger.left + width <= edge;
    const end = !fits && trigger.right - width >= 8;
    setPlace({
      up,
      end,
      // Too wide to line up with either side of the trigger: moved left just far enough to fit.
      shift: fits || end ? 0 : Math.max(8, edge - width) - trigger.left,
      maxHeight: Math.min(256, Math.max(96, up ? above : below)),
    });
  }, [open, options.length]);

  // Moving through the options with the keyboard keeps the active one in view.
  useEffect(() => {
    if (!open) return;
    const option = document.getElementById(`${listId}-${active}`);
    if (option && typeof option.scrollIntoView === "function") option.scrollIntoView({ block: "nearest" });
  }, [open, active, listId]);

  const menuStyle: CSSProperties | undefined = place
    ? {
        maxHeight: place.maxHeight,
        ...(place.up ? { top: "auto", bottom: "calc(100% + 4px)" } : {}),
        ...(place.end ? { left: "auto", right: 0 } : place.shift ? { left: place.shift } : {}),
      }
    : undefined;

  function choose(index: number) {
    const option = options[index];
    if (!option) return;
    onChange(option.value);
    setOpen(false);
  }

  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
    if (event.key === "Escape" && open) {
      event.preventDefault();
      event.stopPropagation();
      setOpen(false);
      return;
    }
    if (!open && (event.key === "ArrowDown" || event.key === "ArrowUp" || event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      setOpen(true);
      return;
    }
    if (!open) return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActive((index) => Math.min(index + 1, options.length - 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive((index) => Math.max(index - 1, 0));
    } else if (event.key === "Home") {
      event.preventDefault();
      setActive(0);
    } else if (event.key === "End") {
      event.preventDefault();
      setActive(Math.max(options.length - 1, 0));
    } else if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      choose(active);
    } else if (event.key === "Tab") {
      setOpen(false);
    }
  }

  return (
    <div ref={root} className={cn("select", block && "select-block", className)}>
      <button
        id={id}
        type="button"
        role="combobox"
        className="select-trigger"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        aria-activedescendant={open ? `${listId}-${active}` : undefined}
        onClick={() => setOpen((current) => !current)}
        onKeyDown={onKeyDown}
      >
        <span className={cn("min-w-0 truncate", selected ? "" : "text-[var(--muted)]")}>{selected?.label ?? placeholder}</span>
        <ChevronDown aria-hidden size={16} />
      </button>
      {open ? (
        <div ref={menu} id={listId} role="listbox" className="select-menu" style={menuStyle} aria-label={selected?.label ?? placeholder}>
          {options.map((option, index) => (
            <div key={option.value} role="presentation">
              {option.group && option.group !== options[index - 1]?.group ? (
                <p className="select-group" role="presentation">{option.group}</p>
              ) : null}
              <button
                id={`${listId}-${index}`}
                type="button"
                role="option"
                aria-label={option.label}
                aria-selected={option.value === value}
                tabIndex={-1}
                className={cn("select-option", index === active && "select-option-active")}
                onMouseEnter={() => setActive(index)}
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => choose(index)}
              >
                <span className="min-w-0">{option.label}</span>
                {option.value === value ? <Check aria-hidden size={14} className="shrink-0" /> : <span className="w-3.5 shrink-0" />}
              </button>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}
